import logging, yaml, sys, os
from logging.handlers import RotatingFileHandler

class LoggingWrapper:
    def __init__(self):
        self.__handlers: dict[str, logging.Handler] = {}
        self.__loggers: set[str] = set()

    def init(self, config_file_path:str):
        if not os.path.exists(config_file_path):
            return

        with open(config_file_path, encoding="utf-8") as config_file:
            config = yaml.safe_load(config_file) or {}

        # 1. Formatters
        formatters = {}

        for name, settings in config.get("formatters", {}).items():
            formatters[name] = logging.Formatter(
                fmt=settings.get("format"),
                datefmt=settings.get("datefmt"),
                style=settings.get("style", "%"),
            )

        # 2. Handlers
        handlers = {}

        handler_classes = {
            "logging.FileHandler": logging.FileHandler,
            "logging.handlers.RotatingFileHandler": RotatingFileHandler,
            "logging.StreamHandler": logging.StreamHandler,
        }

        try:
            for name, settings in config.get("handlers", {}).items():
                options = settings.copy()

                class_name = options.pop("class")
                level = options.pop("level", None)
                formatter_name = options.pop("formatter", None)

                handler_class = handler_classes[class_name]

                if class_name == "logging.StreamHandler":
                    stream = options.pop("stream", "ext://sys.stderr")
                    options["stream"] = {
                        "ext://sys.stdout": sys.stdout,
                        "ext://sys.stderr": sys.stderr,
                    }[stream]

                handler = handler_class(**options)
                handlers[name] = handler

                if level is not None:
                    handler.setLevel(level)

                if formatter_name:
                    handler.setFormatter(formatters[formatter_name])

            # 3. Check loggers before modifying their configuration
            logger_configs = config.get("loggers", {})

            for name, settings in logger_configs.items():
                if name != "hcs" and not name.startswith("hcs."):
                    raise ValueError(f"Logger hors du contrôleur : {name}")

                for handler_name in settings.get("handlers", []):
                    if handler_name not in handlers:
                        raise ValueError(f"Handler inconnu : {handler_name}")

        except Exception:
            for handler in handlers.values():
                handler.close()
            raise

        # 4. Remove old handlers when reloading
        for name in self.__loggers:
            logger = logging.getLogger(name)

            for handler in list(logger.handlers):
                if handler in self.__handlers.values():
                    logger.removeHandler(handler)

            logger.setLevel(logging.NOTSET)
            logger.propagate = True

        for handler in self.__handlers.values():
            handler.close()

        self.__handlers.clear()
        self.__loggers.clear()

        # 5. Configure loggers
        for name, settings in logger_configs.items():
            logger = logging.getLogger(name)

            logger.setLevel(settings.get("level", "NOTSET"))
            logger.propagate = settings.get("propagate", name != "hcs")

            for handler_name in settings.get("handlers", []):
                logger.addHandler(handlers[handler_name])

            self.__loggers.add(name)

        self.__handlers.update(handlers)

    def close(self):
        for name in self.__loggers:
            logger = logging.getLogger(name)

            for handler in list(logger.handlers):
                if handler in self.__handlers.values():
                    logger.removeHandler(handler)

        for handler in self.__handlers.values():
            handler.close()

        self.__handlers.clear()
        self.__loggers.clear()