"""Running the tests must never write into a real shop's app.log.

Logs may only land in throwaway folders: the suite's own data folder (which CI
may choose), pytest's per-test temporary folders, or the system temp folder.
"""
import logging
import os
import tempfile
from logging.handlers import RotatingFileHandler


def _inside(path, root):
    path, root = os.path.realpath(path), os.path.realpath(root)
    return path == root or path.startswith(root + os.sep)


def test_every_log_file_is_inside_a_throwaway_folder(tmp_path_factory):
    import core.logger  # noqa: F401
    import core.pos_service  # noqa: F401
    import core.reports_service  # noqa: F401
    throwaway = [os.environ["PHARMA_KHAATO_TEST_LOG_ROOT"], str(tmp_path_factory.getbasetemp()),
                 tempfile.gettempdir()]
    files = [handler.baseFilename
             for logger in logging.root.manager.loggerDict.values() if isinstance(logger, logging.Logger)
             for handler in logger.handlers if isinstance(handler, RotatingFileHandler)]
    assert files
    assert all(any(_inside(path, root) for root in throwaway) for path in files), files

