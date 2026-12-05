"""Running the tests must never write into a real shop's app.log."""
import logging
import os
from logging.handlers import RotatingFileHandler


def test_every_log_file_is_inside_the_test_data_dir():
    import core.logger  # noqa: F401
    import core.pos_service  # noqa: F401
    import core.reports_service  # noqa: F401
    # conftest (or CI) points logs at a throwaway folder; every file log must stay inside it.
    root = os.path.realpath(os.environ["PHARMA_KHAATO_TEST_LOG_ROOT"])
    files = [handler.baseFilename
             for logger in logging.root.manager.loggerDict.values() if isinstance(logger, logging.Logger)
             for handler in logger.handlers if isinstance(handler, RotatingFileHandler)]
    assert files
    assert all(os.path.realpath(path).startswith(root + os.sep) for path in files), files
