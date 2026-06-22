from django.contrib.admin.apps import AdminConfig


class SigeeAdminConfig(AdminConfig):
    """
    Admin config que esconde modelos do allauth sem utilidade operacional no SIGEE.

    O login Google real corre por `GoogleIdTokenLogin` (verificação direta do
    id_token via biblioteca `google-auth`) e a autorização é feita pelos modelos
    de convite (`Invitation`/`Invite`). O pipeline social do allauth
    (`SocialApp`/`SocialAccount`/`SocialToken`) não participa nesse fluxo:

    - as credenciais Google vêm de `SOCIALACCOUNT_PROVIDERS[...]["APP"]` (settings),
      pelo que nenhum registo `SocialApp` na BD é necessário;
    - nenhum `SocialAccount`/`SocialToken` é criado pelo login em uso.

    Expor estes modelos no admin apenas convida a configuração manual divergente,
    por isso fazem-se `unregister` aqui — depois do `autodiscover` do admin, de
    forma independente da ordem das apps em INSTALLED_APPS. Não se remove o allauth
    do projeto (ainda é dependência do dj-rest-auth), apenas a sua superfície no admin.
    """

    def ready(self):
        super().ready()  # corre o autodiscover do admin antes de mexer no registry

        from django.contrib import admin

        try:
            from allauth.socialaccount.models import (
                SocialApp,
                SocialAccount,
                SocialToken,
            )
        except ImportError:  # allauth ausente: nada a esconder
            return

        for model in (SocialApp, SocialAccount, SocialToken):
            try:
                admin.site.unregister(model)
            except admin.sites.NotRegistered:
                pass
