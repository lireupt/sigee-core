# Autenticação

O SIGEE tem uma abstração de provider para autenticação institucional. A base de código genérica mantém atualmente a Google como provider funcional e inclui estruturas desativadas para providers futuros.

## Estado Atual dos Providers

- Google: funcional para utilizadores institucionais.
- Microsoft: apenas estrutura de provider.
- LDAP: apenas estrutura de provider.
- Local: apenas estrutura de provider para utilizadores institucionais; os fluxos de empresa/palavra-passe são separados.

Os utilizadores de empresa e tutores de empresa usam credenciais geridas pela aplicação e fluxos de convite/integração inicial. Estes fluxos estão intencionalmente separados da autenticação institucional com Google.

## Seleção de Provider

Usar:

```env
AUTH_PROVIDER=google
```

Os nomes de providers suportados são reconhecidos pela configuração, mas atualmente apenas a Google está implementada de ponta a ponta.

## Configuração Google

Configurar o backend:

```env
AUTH_PROVIDER=google
AUTH_ALLOWED_EMAIL_DOMAINS=escola.example
GOOGLE_CLIENT_ID=your-google-client-id
GOOGLE_CLIENT_SECRET=your-google-client-secret
```

Configurar a build do frontend:

```env
VITE_GOOGLE_CLIENT_ID=your-google-client-id
```

Na Google Cloud Console, configurar:

- Origens JavaScript autorizadas para o domínio do frontend.
- Definições de redirect/cliente autorizadas exigidas pelo fluxo de identidade Google selecionado.
- Restrições de Workspace/domínio alinhadas com a política da instituição.

## Política de Domínio Institucional

A admissão de emails de utilizadores institucionais é controlada por:

- `AUTH_ALLOWED_EMAIL_DOMAINS`
- `SIGEE_SCHOOL_EMAIL_DOMAIN`
- `SIGEE_STUDENT_EMAIL_REGEX`
- `SIGEE_DIRECTOR_EMAIL_REGEX`
- `SIGEE_TECHNICIAN_EMAIL_REGEX`

Se `AUTH_ALLOWED_EMAIL_DOMAINS` estiver vazio, o SIGEE usa `SIGEE_SCHOOL_EMAIL_DOMAIN` como valor de reserva.

## Ativação Futura de Providers

Antes de ativar autenticação institucional Microsoft, LDAP ou Local:

- Implementar verificação de token/palavra-passe para o provider.
- Mapear claims de identidade do provider para os campos de identidade do SIGEE.
- Validar a política de domínio e a classificação de perfis.
- Adicionar testes de provisioning.
- Adicionar testes de login, relogin, convite e rejeição.
- Adicionar documentação operacional para segredos e configuração específica do provider.
- Manter as credenciais de empresa separadas, exceto se uma decisão explícita de produto alterar esse limite.

## Limites Atuais

- A Google é o único provider institucional pronto para produção.
- As flags dos providers Microsoft, LDAP e Local devem permanecer desativadas até a implementação estar completa.
- O comportamento atual de JWT/cookies é independente da seleção do provider e não deve ser alterado como parte da ativação de providers.
