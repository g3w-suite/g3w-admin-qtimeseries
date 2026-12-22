# coding=utf-8
""""

.. note:: This program is free software; you can redistribute it and/or modify
    it under the terms of the Mozilla Public License 2.0.

"""

__author__ = 'lorenzetti@gis3w.it'
__date__ = '2021-11-24'
__copyright__ = 'Copyright 2015 - 2021, Gis3w'

from django.conf import settings
from django.apps import apps
from qdjango.models import Layer
from django.dispatch import receiver
from core.signals import \
    after_serialized_project_layer, \
    initconfig_plugin_start
from core.utils.qgisapi import get_qgis_layer
from base.version import get_version

from qgis.PyQt.QtCore import QDate, QDateTime, Qt
from qgis.core import Qgis
from datetime import datetime, timezone
import json


_VECTOR_LAYER_TYPES = (
    Layer.TYPES.postgres,
    Layer.TYPES.spatialite,
    Layer.TYPES.wfs,
    Layer.TYPES.ogr,
    Layer.TYPES.delimitedtext,
    Layer.TYPES.arcgisfeatureserver,
    Layer.TYPES.mssql,
    Layer.TYPES.virtual,
    Layer.TYPES.oracle,
)


def _get_qgis_start_end_temporal_properties(layer):
    if layer.layer_type not in _VECTOR_LAYER_TYPES:
        return None, None

    qgs_maplayer = get_qgis_layer(layer)
    temporal_properties = qgs_maplayer.temporalProperties()
    mode = temporal_properties.mode() if temporal_properties is not None else None
    if temporal_properties is not None and temporal_properties.isActive() and \
            isinstance(mode, Qgis.VectorTemporalMode) and \
            mode == Qgis.VectorTemporalMode.FeatureDateTimeStartAndEndFromFields:
        return qgs_maplayer, {
            'mode': 'FeatureDateTimeStartAndEndFromFields',
            'start_field': temporal_properties.startField(),
            'end_field': temporal_properties.endField(),
        }
    return qgs_maplayer, None


@receiver(initconfig_plugin_start)
def set_initconfig_value(sender, **kwargs):
    """
    Set base qtimeseries data for initconfig
    """
    Project = apps.get_app_config(kwargs['projectType']).get_model('project')
    project_layers = {}

    # VECTOR TIME SERIES (temporal properties from QGIS project)
    # ==========================================================
    temporal_layers = 0

    for pl in Project.objects.get(pk=kwargs['project']).layer_set.all():
        project_layers.update({
            pl.pk: pl
        })

        if pl.temporal_properties:
            if pl.layer_type != Layer.TYPES.wms or pl.external:
                temporal_layers += 1
        elif pl.layer_type != Layer.TYPES.wms:
            _, qgis_temporal_properties = _get_qgis_start_end_temporal_properties(pl)
            if qgis_temporal_properties:
                temporal_layers += 1

    if temporal_layers == 0:
        return None

    toret = {
        'qtimeseries': {
            'version': get_version(),
            'gid': "{}:{}".format(kwargs['projectType'], kwargs['project']),
            'layers': [], #TODO: to remove  and tell to g3w-client developers
            'sidebar': {
                'id': 'qtimeseries',
                'title': 'plugins.qtimeseries.title',
                'open': False,
                'collapsible': False,
                'closewhenshowviewportcontent': False,
                'icon': 'time',
                'iconColor': '#25bce9',
                'mobile': True,
                'sidebarOptions': { 'position': 'catalog' },
            },
            'steps': [
                { 'moment': '100:years', 'label': 'centuries', 'qgis': 'c' },
                { 'moment': '10:years', 'label': 'decades', 'qgis': 'dec' },
                { 'moment': 'years', 'label': 'years', 'qgis': 'y' },
                { 'moment': 'months', 'label':  'months', 'qgis': 'mon' },
                { 'moment': '7:days', 'label': 'weeks', 'qgis': 'wk' },
                { 'moment': 'days', 'label': 'days', 'qgis': 'd' },
                { 'moment': 'hours', 'label': 'hours', 'qgis': 'h' },
                { 'moment': 'minutes', 'label': 'minutes', 'qgis': 'min' },
                { 'moment': 'seconds', 'label': 'seconds', 'qgis': 's' },
                { 'moment': 'milliseconds', 'label': 'milliseconds', 'qgis': 'ms' },
            ],
        },
    }

    return toret

@receiver(after_serialized_project_layer)
def add_qtimeseries(sender, **kwargs):
    """
    Receiver to add 'qtimeseries' layer property
    """

    data = {
        'operation_type': 'update',
        'values': {},
    }

    layer = kwargs['layer']
    has_temporal_properties = bool(layer.temporal_properties)
    temporal_properties = json.loads(layer.temporal_properties) if has_temporal_properties else None
    qgs_maplayer = None

    if temporal_properties is None:
        qgs_maplayer, qgis_temporal_properties = _get_qgis_start_end_temporal_properties(layer)
        if qgis_temporal_properties is not None:
            temporal_properties = qgis_temporal_properties

    if has_temporal_properties or temporal_properties is not None:
        data['values']['qtimeseries'] = temporal_properties

        if data['values']['qtimeseries'] and data['values']['qtimeseries']['mode'] in (
                'FeatureDateTimeInstantFromField',
                'FeatureDateTimeStartAndEndFromFields'):
            if qgs_maplayer is None:
                qgs_maplayer = get_qgis_layer(layer)

            # Add start_date end end_date:
            if data['values']['qtimeseries']['mode'] == 'FeatureDateTimeInstantFromField':
                start_field = end_field = data['values']['qtimeseries']['field']
            else:
                start_field = data['values']['qtimeseries']['start_field']
                end_field = data['values']['qtimeseries']['end_field']

            fields = qgs_maplayer.fields()
            data['values']['qtimeseries']['start_date'] = qgs_maplayer.minimumValue(
                fields.indexFromName(start_field))
            data['values']['qtimeseries']['end_date'] = qgs_maplayer.maximumValue(
                fields.indexFromName(end_field))
            bounds = (
                data['values']['qtimeseries']['start_date'],
                data['values']['qtimeseries']['end_date'],
            )
            if any(value is None or (
                    isinstance(value, (QDate, QDateTime)) and value.isNull())
                   for value in bounds):
                del data['values']['qtimeseries']
            else:
                for key in ('start_date', 'end_date'):
                    value = data['values']['qtimeseries'][key]
                    if isinstance(value, QDate):
                        value = datetime.fromisoformat(value.toString(Qt.DateFormat.ISODate))
                    elif isinstance(value, QDateTime):
                        value = datetime.fromisoformat(
                            value.toString(Qt.DateFormat.ISODateWithMs).replace('Z', '+00:00')
                        )
                    if isinstance(value, datetime):
                        if value.tzinfo is None:
                            value = value.replace(tzinfo=timezone.utc)
                        value = value.astimezone(timezone.utc).isoformat().replace('+00:00', 'Z')
                    data['values']['qtimeseries'][key] = value

        if data['values'].get('qtimeseries') and \
                data['values']['qtimeseries']['mode'] in (
                    'RasterTemporalRangeFromDataProvider',
                    'MeshTemporalRangeFromDataProvider'):

            # If layer is a wms only for external
            if layer.layer_type != Layer.TYPES.wms or \
                    layer.layer_type == Layer.TYPES.wms and layer.external:

                # Add start_date end end_date:
                data['values']['qtimeseries']['start_date'] = data['values']['qtimeseries']['range'][0]
                data['values']['qtimeseries']['end_date'] = data['values']['qtimeseries']['range'][1]
                del (data['values']['qtimeseries']['range'])
            else:
                del (data['values']['qtimeseries'])

    return data