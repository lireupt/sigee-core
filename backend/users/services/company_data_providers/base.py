class CompanyDataProviderError(Exception):
    pass


class CompanyDataProviderNotFound(CompanyDataProviderError):
    pass


class CompanyDataProviderUnavailable(CompanyDataProviderError):
    pass


class CompanyDataProviderInvalidResponse(CompanyDataProviderError):
    pass


class CompanyDataProviderDisabled(CompanyDataProviderError):
    pass
