class PremierDraftError(Exception):
    status_code = 400


class NotFoundError(PremierDraftError):
    status_code = 404


class ConflictError(PremierDraftError):
    status_code = 409


class UpstreamUnavailableError(PremierDraftError):
    status_code = 503

