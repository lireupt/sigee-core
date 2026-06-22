# Configuração

O SIGEE é configurado através de variáveis de ambiente e dados institucionais persistidos. As variáveis de ambiente são a base da implantação; as definições persistidas são usadas para campos públicos da instituição que os administradores podem editar após a instalação.

## Variáveis da Instituição

Variáveis `SIGEE_*` comuns:

- `SIGEE_PRODUCT_NAME`: nome do produto. Predefinição: `SIGEE`.
- `SIGEE_PLATFORM_NAME`: nome apresentado da plataforma.
- `SIGEE_INSTITUTION_NAME`: nome da instituição.
- `SIGEE_INSTITUTION_SHORT_NAME`: nome curto.
- `SIGEE_SCHOOL_EMAIL_DOMAIN`: domínio de email institucional, por exemplo `escola.example`.
- `SIGEE_PUBLIC_DOMAIN`: domínio web público, por exemplo `sigee.example`.
- `SIGEE_COUNTRY`: código do país.
- `SIGEE_LANGUAGE`: locale.
- `SIGEE_TIMEZONE`: timezone do Django.
- `SIGEE_SUPPORT_EMAIL`: email público de suporte.
- `SIGEE_PRIVACY_POLICY_URL`: URL pública da política de privacidade.
- `SIGEE_TERMS_URL`: URL pública dos termos.
- `SIGEE_STUDENT_EMAIL_TEMPLATE`: formato de email de aluno, por exemplo `a{process_number}@escola.example`.
- `SIGEE_STUDENT_EMAIL_REGEX`: regex usada para identificar emails de alunos.
- `SIGEE_DIRECTOR_EMAIL_REGEX`: regex usada para identificar emails de diretores.
- `SIGEE_TECHNICIAN_EMAIL_REGEX`: regex usada para identificar emails de técnicos.
- `SIGEE_API_TITLE`: título da documentação da API.

## Política de Domínio e Email

Definir:

```env
SIGEE_SCHOOL_EMAIL_DOMAIN=escola.example
AUTH_ALLOWED_EMAIL_DOMAINS=escola.example
SIGEE_STUDENT_EMAIL_TEMPLATE=a{process_number}@escola.example
SIGEE_STUDENT_EMAIL_REGEX=^a(?P<process_number>\d+)@escola\.example$
SIGEE_DIRECTOR_EMAIL_REGEX=^[a-z]+(?:\.[a-z]+)+@escola\.example$
SIGEE_TECHNICIAN_EMAIL_REGEX=^[a-z]+(?:-[a-z]+)+@escola\.example$
```

Usar valores separados por vírgulas para permitir vários domínios:

```env
AUTH_ALLOWED_EMAIL_DOMAINS=escola.example,staff.escola.example
```

## Envio de Email

Necessário para convites, notificações e fluxos de palavra-passe:

```env
EMAIL_HOST=smtp.example.com
EMAIL_PORT=587
EMAIL_USE_TLS=True
EMAIL_HOST_USER=smtp-user
EMAIL_HOST_PASSWORD=smtp-password
DEFAULT_FROM_EMAIL=no-reply@sigee.example
```

Usar palavras-passe SMTP específicas da aplicação quando o provider o suportar.

## Autenticação

Seleção atual de provider:

```env
AUTH_PROVIDER=google
GOOGLE_CLIENT_ID=your-google-client-id
GOOGLE_CLIENT_SECRET=your-google-client-secret
```

Variável relacionada da build do frontend:

```env
VITE_GOOGLE_CLIENT_ID=your-google-client-id
```

Ver [Autenticação](authentication.md) para o estado e limitações dos providers.

## Flags de Funcionalidade

Flags comuns:

```env
FEATURE_SUPER_DIRECTOR=true
FEATURE_GOOGLE_WORKSPACE=true
FEATURE_COMPANY_TUTOR_WORKFLOW=true
FEATURE_DAILY_LOG_VALIDATION=true
FEATURE_RETROACTIVE_CORRECTION=true
FEATURE_LOCAL_AUTH=false
FEATURE_MICROSOFT_AUTH=false
FEATURE_LDAP_AUTH=false
```

As flags de providers desativados devem permanecer `false` até o provider correspondente estar implementado e validado.

## Definições de Segurança

Produção deve definir:

```env
DJANGO_DEBUG=False
DJANGO_SECRET_KEY=generate-a-long-random-value
DJANGO_JWT_SIGNING_KEY=generate-a-long-random-value
DJANGO_ALLOWED_HOSTS=sigee.example
DJANGO_CORS_ALLOWED_ORIGINS=https://sigee.example
DJANGO_CSRF_TRUSTED_ORIGINS=https://sigee.example
DJANGO_CACHE_URL=redis://redis:6379/1
```

Gerar segredos com:

```bash
python3 -c "import secrets; print(secrets.token_urlsafe(64))"
python3 -c "import secrets; print(secrets.token_hex(64))"
```

## Exemplo de `.env` Local

```env
ENV=development
DJANGO_DEBUG=True
DJANGO_SECRET_KEY=dev-secret-change-me
SIGEE_INSTITUTION_NAME=Escola de Demonstração
SIGEE_SCHOOL_EMAIL_DOMAIN=escola.example
AUTH_PROVIDER=google
AUTH_ALLOWED_EMAIL_DOMAINS=escola.example
DJANGO_ALLOWED_HOSTS=localhost,127.0.0.1,backend,web
DJANGO_CORS_ALLOWED_ORIGINS=http://localhost:5173,http://127.0.0.1:5173
DJANGO_CSRF_TRUSTED_ORIGINS=http://localhost:5173,http://127.0.0.1:5173
EMAIL_HOST=sandbox.smtp.example
EMAIL_PORT=2525
EMAIL_USE_TLS=True
DEFAULT_FROM_EMAIL=no-reply@localhost
GOOGLE_CLIENT_ID=your-google-client-id
GOOGLE_CLIENT_SECRET=your-google-client-secret
```
