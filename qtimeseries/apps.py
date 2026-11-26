from django.apps import AppConfig
from qgis.PyQt.QtCore import QDateTime, Qt


def _qdatetime_isoformat(value):
    date_format = Qt.DateFormat.ISODateWithMs if value.time().msec() else Qt.DateFormat.ISODate
    return value.toString(date_format)


class QTimeSeriesConfig(AppConfig):
    name = 'qtimeseries'

    def ready(self):
        # Older G3W-ADMIN versions call isoformat() while importing temporal layers.
        if not hasattr(QDateTime, 'isoformat'):
            setattr(QDateTime, 'isoformat', _qdatetime_isoformat)
        from . import receivers