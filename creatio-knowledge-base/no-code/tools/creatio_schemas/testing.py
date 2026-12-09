"""Tool requirements for plain-script tests."""

from functools import wraps
import shutil


def needs(*tools: str):
    """Skip a test when a required tool is missing from PATH."""
    def decorate(test):
        @wraps(test)
        def wrapper(*args, **kwargs):
            wrapper.skipped = False
            for tool in tools:
                if shutil.which(tool) is None:
                    wrapper.skipped = True
                    print(f"skipped {test.__name__}: needs {tool}")
                    return
            return test(*args, **kwargs)

        return wrapper

    return decorate
