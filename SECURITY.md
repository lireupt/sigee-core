# Notas de Segurança do SIGEE

Este documento reúne orientação operacional de segurança para o SIGEE. Para a postura mais ampla de produção (HSTS, cookies seguros, geração de segredos, etc.), ver também [README.md -> Notas de Segurança](README.md#notas-de-seguranca).

## Content Security Policy (CSP)

A CSP é aplicada na **camada Nginx em produção**, não no Django. O Nginx é o único ponto de entrada público, e a SPA Vue é servida diretamente como ficheiros estáticos a partir do Nginx. O Django nunca participa no serviço da SPA, pelo que um middleware Django (por exemplo `django-csp`) falharia a superfície mais crítica e arriscaria duplicar headers em `/api/`, `/admin/` e `/accounts/`. Manter a CSP num único local (Nginx) evita esse conflito.

### Onde Está Definida

- Template: [deploy/nginx/default.conf.template](deploy/nginx/default.conf.template)
- Alternância de modo (Report-Only vs efetivo): variável de ambiente `CSP_HEADER_NAME`, renderizada por `envsubst` no arranque do container. A lista de permissão de filtros está em [deploy/compose.prod.yml](deploy/compose.prod.yml) (`NGINX_ENVSUBST_FILTER`).
- Modo predefinido: **`Content-Security-Policy-Report-Only`** (nunca bloqueia).
- Exemplo: [deploy/.env.prod.example](deploy/.env.prod.example).
- Dev (`docker compose up`, `pnpm run dev`): não é aplicada CSP. O HMR do Vite depende de `eval` e scripts inline, que qualquer CSP razoável proíbe; adicionar CSP em dev quebraria o ciclo de desenvolvimento sem proteger nada.

### Resumo da Política

São emitidas três políticas, uma por classe de localização:

1. **SPA (predefinição ao nível do servidor).** Base estrita:
   - `default-src 'self'`
   - `script-src 'self' https://accounts.google.com` (sem `'unsafe-inline'`, sem `'unsafe-eval'`; o Vite emite bundles ES module)
   - `style-src 'self' 'unsafe-inline'` (Vue/Nuxt UI injeta estilos scoped em tempo de execução; substituir isto por hashes/nonces está acompanhado separadamente)
   - `img-src 'self' data: blob: https:` (avatares Google, logos configuráveis de instituições/empresas)
   - `font-src 'self' data:`
   - `connect-src 'self' https://accounts.google.com https://www.googleapis.com`
   - `frame-src https://accounts.google.com` (iframe de sign-in GSI)
   - `frame-ancestors 'none'`, `form-action 'self'`, `base-uri 'self'`, `object-src 'none'`, `worker-src 'self' blob:`, `manifest-src 'self'`

2. **`/api/docs/` e `/api/redoc/`.** Swagger UI e Redoc (drf-spectacular) carregam JS/CSS de `cdn.jsdelivr.net` e fontes de `fonts.gstatic.com`. `unsafe-inline` em scripts é necessário pelo bootstrap em tempo de execução do Swagger UI; fica limitado apenas a estas duas rotas.

3. **`/admin/`.** A administração Django usa estilos inline e assets da mesma origem. Não são permitidas origens de terceiros.

Cabeçalhos complementares definidos juntamente com a CSP em cada localização: `X-Content-Type-Options`, `X-Frame-Options: DENY`, `Referrer-Policy: strict-origin-when-cross-origin`, `Permissions-Policy` (camera/mic/geolocation/payment todos negados).

> Nota Nginx: `add_header` dentro de um bloco `location` **substitui** todos os `add_header` do âmbito envolvente; não faz merge. Cada localização que substitui a CSP também volta a declarar os outros headers de segurança. Mantê-los sincronizados se for adicionado um novo header ao nível do servidor.

### Como Testar

1. **Teste local do template** (corre em CI via pytest):

   ```bash
   docker compose exec web pytest core/tests/test_csp_template.py
   ```

   Confirma que o template fixa as diretivas obrigatórias, nunca permite `'unsafe-eval'` nem origens universais, e que a predefinição de produção é Report-Only.

2. **Num ambiente implantado** (Report-Only ou efetivo):

   ```bash
   curl -sI https://<your-domain>/                  \
     | grep -i 'content-security-policy'
   curl -sI https://<your-domain>/api/docs/         \
     | grep -i 'content-security-policy'
   curl -sI https://<your-domain>/admin/login/      \
     | grep -i 'content-security-policy'
   ```

   Deve surgir `Content-Security-Policy-Report-Only` (ou `Content-Security-Policy` quando estiver efetivo) com políticas diferentes para `/`, `/api/docs/` e `/admin/`.

3. **Browser**: abrir DevTools -> Console durante login e navegação na app. Em modo Report-Only, as violações aparecem como avisos; em modo efetivo, também bloqueiam o recurso.

### Como Ajustar se Surgir um Recurso Bloqueado

1. Reproduzir a violação em DevTools (separadores Console + Network) e copiar o **URI bloqueado** e a **diretiva violada** do relatório.
2. Decidir se o recurso deve ser permitido:
   - Se for um novo fornecedor (analytics, CDN, fontes): adicionar a **origem exata** (scheme + host) à diretiva relevante em [deploy/nginx/default.conf.template](deploy/nginx/default.conf.template). Nunca adicionar `*` ou `https:` como permissão genérica.
   - Se for JS inline injetado por código nosso: refatorar para um ficheiro externo. **Não** adicionar `'unsafe-inline'` a `script-src`.
   - Se for CSS inline nosso: preferir CSS externo ou `<style>` scoped do Vue (o Vite extrai-os em tempo de build).
3. Atualizar o teste correspondente em `backend/core/tests/test_csp_template.py` para fixar a nova diretiva.
4. Reimplantar primeiro em Report-Only; confirmar que a violação desapareceu; depois promover para modo efetivo alterando `CSP_HEADER_NAME` em `deploy/.env.prod`.

### Lançamento: Report-Only -> Efetivo

1. Publicar a política com `CSP_HEADER_NAME=Content-Security-Policy-Report-Only` (esta é a predefinição em [deploy/.env.prod.example](deploy/.env.prod.example)).
2. Exercitar os fluxos principais (login com Google, submissão de registo diário de aluno, revisão de atribuições pelo diretor, imports de super diretor, integração inicial de empresa, administração Django, `/api/docs/`).
3. Recolher violações na consola do browser e em qualquer endpoint externo `report-uri` se for configurado mais tarde.
4. Quando estiver limpo durante uma semana completa de uso típico, alterar:

   ```ini
   # deploy/.env.prod
   CSP_HEADER_NAME=Content-Security-Policy
   ```

   ```bash
   docker compose -f deploy/compose.prod.yml up -d nginx
   ```

5. Repetir os testes `curl` acima e confirmar que o novo nome do header está presente.

## Proteção contra Força Bruta (throttling + bloqueio de conta)

O SIGEE defende login com palavra-passe com duas camadas independentes que se complementam:

| Camada | Âmbito | Implementado por | Limites |
|---|---|---|---|
| Throttle DRF | Por IP (+ email) | `users/throttles.py`, `REST_FRAMEWORK.DEFAULT_THROTTLE_RATES` | por exemplo `company_login: 5/minute`, `company_password_reset: 5/hour` |
| Bloqueio de conta | Por email submetido | [backend/core/security/account_lockout.py](backend/core/security/account_lockout.py) | 5 falhas em 15 min -> bloqueio de 15 min |

**Porquê duas camadas.** Um atacante de IP único é travado pelo throttle. Um atacante distribuído que roda IPs passa pelo throttle (cada IP envia poucos pedidos), pelo que o bloqueio de conta é a segunda barreira: conta falhas *por email submetido* e bloqueia a conta independentemente do IP de origem.

### Como Funciona (bloqueio de conta)

1. Cada falha de palavra-passe em `/api/auth/company/login/`, `/api/auth/business/login/` e `/api/auth/school/login/` chama `register_failed_attempt(email)`.
2. A cache guarda a contagem sob um hash SHA-256 do email em minúsculas, para que o backend de cache nunca guarde o email em texto simples.
3. Quando `ACCOUNT_LOCKOUT_MAX_ATTEMPTS` (predefinição 5) falha dentro de `ACCOUNT_LOCKOUT_WINDOW_SECONDS` (predefinição 15 min), o email fica bloqueado por `ACCOUNT_LOCKOUT_DURATION_SECONDS` (predefinição 15 min).
4. Enquanto estiver bloqueado, todos os pedidos aos endpoints de palavra-passe devolvem `401 {"detail": "Credenciais inválidas."}` — **idêntica byte a byte** às respostas de "palavra-passe errada" e "email desconhecido". O estado bloqueado nunca é exposto ao cliente.
5. Um login bem-sucedido limpa o contador; um bloqueio ativo **não** é contornado por uma palavra-passe correta. Só a expiração do bloqueio ou um reset por admin o limpa.

### O que Não é Bloqueado (por desenho)

- **Google OAuth (`/dj-rest-auth/google/`)** — a Google é o identity provider; já confiamos na verificação do ID token.
- **Refresh, logout, aceitação de convite, reposição de palavra-passe** — fluxos baseados em token, sem palavra-passe para brute-force.
- **Pedido de reposição de palavra-passe** — bloquear pedidos de reset permitiria a um atacante fazer DoS a uma vítima ao abusar de `forgot password` para o email dela. O throttle DRF (`company_password_reset: 5/hour`) trata abuso aqui.

### Resistência a Enumeração

Falhas para emails desconhecidos contam para o mesmo bucket de bloqueio que falhas para emails conhecidos. Sem isto, um atacante poderia distinguir "email existe / contador avança" de "email não existe / contador silencioso". Com isto, as duas respostas são indistinguíveis por timing ou por transições de estado visíveis ao cliente.

### Desbloqueio por Admin

```bash
docker compose exec web python manage.py unlock_account victim@example.com
```

O comando limpa o contador de falhas e a flag de bloqueio, e regista a reposição em auditoria sob `account_lockout.admin_reset`. Opcionalmente, passar `--by-user-id 42` para marcar o admin responsável no log.

### Afinação

As quatro opções estão em `core/settings.py` e aceitam overrides por env:

| Variável env | Predefinição | Efeito |
|---|---|---|
| `ACCOUNT_LOCKOUT_MAX_ATTEMPTS` | 5 | Limiar para acionar bloqueio |
| `ACCOUNT_LOCKOUT_WINDOW_SECONDS` | 900 | Janela móvel de falhas |
| `ACCOUNT_LOCKOUT_DURATION_SECONDS` | 900 | Duração do bloqueio |
| `DISABLE_ACCOUNT_LOCKOUT` | `False` em prod, `True` em testes | Interruptor de desativação |

Os testes ativam explicitamente o comportamento de bloqueio com `@override_settings(DISABLE_ACCOUNT_LOCKOUT=False, ...)`, seguindo o mesmo padrão dos testes de throttling existentes.

### Logging

| Evento | Nível | Onde |
|---|---|---|
| `account_lockout.failed_attempt` | INFO | Cada tentativa falhada abaixo do limiar |
| `account_lockout.triggered` | WARNING | Bloqueio ativado |
| `account_lockout.admin_reset` | WARNING | Admin limpou um bloqueio |
| `company_login_locked_out` / `dev_school_login_locked_out` | WARNING | Email bloqueado tentou iniciar sessão |

Os emails nunca são registados em texto simples pela camada de bloqueio, apenas um hash SHA-256 truncado (`email_hash`). O log legado de eventos de login mantém o email mascarado (`u***@example.com`) para rastreabilidade operacional.

## Validação de Uploads

Todos os uploads binários (logos, evidências de registo diário, documentos de atribuição, modelos de documentos, pacotes finais, etc.) são validados por um único módulo: [backend/core/security/uploads.py](backend/core/security/uploads.py).

### O que o Validador Verifica (por ordem)

1. **Existência** — `None` / payload vazio rejeitado.
2. **Tamanho** — limitado por categoria (10 MB para documentos, 5 MB para logos).
3. **Allow-list de extensões** — por categoria. Sufixos em `NEVER_ALLOWED_SUFFIXES` (`.exe`, `.sh`, `.php`, `.js`, etc.) são sempre rejeitados, mesmo que sejam acidentalmente adicionados noutro ponto.
4. **Allow-list de MIME declarado** — o que o cliente enviou em `Content-Type`, comparado com `declared_mimes` do tipo.
5. **Assinatura magic-byte** — os primeiros bytes do payload têm de corresponder ao sufixo (`%PDF-` para PDF, `\xff\xd8\xff` para JPEG, etc.).
6. **MIME real por libmagic** — `python-magic` lê os primeiros 4 KB e pergunta à libmagic qual é o conteúdo real. Se a libmagic discordar do sufixo, o upload é rejeitado. A libmagic é uma dependência suave: se a biblioteca partilhada estiver em falta, o validador continua a executar os passos 1–5 e regista a degradação em `upload_security.libmagic_unavailable`.

Em conjunto, estas barreiras rejeitam um Windows PE renomeado para `report.pdf` com `Content-Type: application/pdf` (a verificação magic-byte falha no passo 5) *e* um ficheiro polyglot cujo prefixo mente sobre o formato real (passo 6).

### Categorias

Definidas em `core.security.uploads`:

| Spec | Sufixos | MIMEs reais | Limite |
|---|---|---|---|
| `DOCUMENT_KIND` | `.pdf .png .jpg .jpeg .webp` | pdf, jpeg, png, webp | 10 MB |
| `OFFICE_DOCUMENT_KIND` | anteriores + `.doc .docx` | adiciona msword, docx, zip, ole | 10 MB |
| `IMAGE_KIND` | `.jpg .jpeg .png .webp` | jpeg, png, webp | 10 MB |
| `LOGO_KIND` | como imagem + `.svg` | adiciona svg+xml, xml | 5 MB |

### Onde Está Integrado

Os locais de chamada passam todos por `core.security.uploads`:

- [internships/serializers.py](backend/internships/serializers.py) reexporta `validate_document_upload` e `FileAttachmentValidationMixin` para `DocumentTemplateSerializer`, `AssignmentDocumentCreateSerializer`, `DailyLogEvidenceUploadSerializer`, `StudentExpectedDayExceptionAttachmentUploadSerializer`.
- `CompanyProfileSerializer.validate_logo` chama `validate_logo_upload`.
- Para endpoints futuros que aceitem um array de ficheiros, chamar `validate_multiple_uploads(files, KIND)`. A função rejeita o *lote inteiro* se qualquer ficheiro individual for inválido; não há uploads parcialmente guardados.

A administração Django está restringida a utilizadores `platform_admin`; os uploads de admin passam por `FileExtensionValidator` nos campos de modelo. O validador centralizado é a fronteira de segurança da superfície pública da API.

### Dependência libmagic

`libmagic1` é instalado na camada Debian em [backend/Dockerfile](backend/Dockerfile) e `python-magic` está fixado em [backend/requirements.txt](backend/requirements.txt). Para desativar temporariamente a libmagic (num ambiente que não a tenha), definir `SIGEE_DISABLE_LIBMAGIC=true`; a barreira magic-byte continua ativa.

### Testes

```bash
docker compose exec web pytest core/tests/test_upload_security.py
```

26 testes cobrem: PDF/JPEG/PNG/WebP válidos, PDF falso com bytes executáveis, bytes aleatórios como JPEG, ficheiro vazio, incompatibilidade MIME/extensão, excesso de tamanho, extensão desconhecida, MIME declarado fora da allow-list, verificação cruzada de MIME real por libmagic, lote de uploads com um ficheiro inválido a rejeitar o lote inteiro e guardas de sanidade de kind-spec que impedem deriva da allow-list.

### O que Está Intencionalmente Fora da CSP

- Ainda não existe endpoint `report-uri` / `report-to` configurado. A consola do browser é a única superfície de reporte durante o lançamento inicial. Se o ruído se tornar operacionalmente relevante, adicionar um endpoint interno ou encaminhar para Sentry e atualizar este documento.
- `django-csp` não está instalado. Reintroduzi-lo apenas se o Django passar a servir páginas que contornem o Nginx (por exemplo, um host de admin separado); caso contrário, a camada Nginx é a fonte única de verdade e evita duplicação de headers.
