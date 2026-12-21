class TopazError(Exception):
    """
        yeah. base for every error in topaz. swimming n shit
    """


class ProfileError(TopazError):
    """
        a profile failed to load or validate
    """

    def __init__(self, path, message, key=None):
        self.path = path
        self.key = key
        where = getattr(path, "name", str(path))
        if key is not None:
            where = f"{where}: {key}"
        super().__init__(f"{where}: {message}")


class TemplateError(TopazError):
    """
        a template referenced an unknown name or used a bad spec.
    """


class ImportError_(TopazError):
    """
        input couldnt be parsed against the source profile
    """
