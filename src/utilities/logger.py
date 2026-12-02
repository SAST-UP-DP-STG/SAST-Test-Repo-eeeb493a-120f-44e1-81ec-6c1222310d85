import logging
import json
from logging import LogRecord
from utilities.config import Config


class JsonFormatter(logging.Formatter):
    def format(self, record: LogRecord) -> str:
        log_record = {
            'timestamp': self.formatTime(record, self.datefmt),
            'name': record.name,
            'level': record.levelname,
            'message': record.getMessage(),
            'filename': record.pathname,
            'lineno': record.lineno,
            'funcName': record.funcName,
        }
        return json.dumps(log_record)


# Create a custom logger
logger = logging.getLogger('askdevops-ai')
logger.setLevel(Config.LOG_LEVEL.upper())

# Create a console handler
console_handler = logging.StreamHandler()

# Create and set the JSON formatter
json_formatter = JsonFormatter()
console_handler.setFormatter(json_formatter)

# Add the handler to the logger
logger.addHandler(console_handler)
