# Operações

Este documento cobre tarefas operacionais de rotina para uma instância SIGEE implantada.

## Estado dos Serviços

```bash
docker compose -f deploy/compose.prod.yml --env-file deploy/.env.prod ps
docker compose -f deploy/compose.prod.yml --env-file deploy/.env.prod logs -f backend
docker compose -f deploy/compose.prod.yml --env-file deploy/.env.prod logs -f nginx
```

## Migrações

O comando do backend de produção executa migrações no arranque. Para executar manualmente:

```bash
docker compose -f deploy/compose.prod.yml --env-file deploy/.env.prod exec backend python manage.py migrate
```

Verificar migrações pendentes antes do lançamento:

```bash
docker compose -f deploy/compose.prod.yml --env-file deploy/.env.prod exec backend python manage.py showmigrations
```

## Cópias de Segurança

Fazer backup, no mínimo, de:

- Base de dados PostgreSQL.
- Volume de media.
- `deploy/.env.prod` guardado num cofre de segredos seguro.
- Certificados Certbot, se não forem facilmente regeneráveis.

Dump da base de dados:

```bash
docker compose -f deploy/compose.prod.yml --env-file deploy/.env.prod exec db pg_dump -U "$POSTGRES_USER" "$POSTGRES_DB" > sigee-backup.sql
```

Restaurar primeiro num ambiente controlado. Não testar restauros diretamente em produção.

## Registos

Registos da aplicação:

```bash
docker compose -f deploy/compose.prod.yml --env-file deploy/.env.prod logs --tail=200 backend
```

Registos do Nginx:

```bash
docker compose -f deploy/compose.prod.yml --env-file deploy/.env.prod logs --tail=200 nginx
```

## Atualização de Versão

Lançamento recomendado:

```bash
git pull --ff-only
docker compose -f deploy/compose.prod.yml --env-file deploy/.env.prod build
docker compose -f deploy/compose.prod.yml --env-file deploy/.env.prod up -d
docker compose -f deploy/compose.prod.yml --env-file deploy/.env.prod exec backend python manage.py check
```

Verificar:

- O frontend carrega.
- O endpoint de health da API ou a documentação da API responde.
- O login na administração funciona.
- Os emails continuam a ser enviados.
- O login OAuth continua a funcionar.

## Renovação de Certificados

Usar o serviço `certbot` em `deploy/compose.prod.yml`. Manter as portas `80` e `443` acessíveis e confirmar que o Nginx serve o caminho de challenge ACME.

## Resolução de Problemas

O frontend não consegue contactar a API:

- Confirmar que `VITE_API_BASE_URL` foi definido antes da build do frontend.
- Reconstruir a imagem `nginx`.
- Verificar as origens CORS e CSRF.

O login com Google falha:

- Verificar `GOOGLE_CLIENT_ID` e `VITE_GOOGLE_CLIENT_ID`.
- Verificar as origens autorizadas na Google Cloud Console.
- Verificar `AUTH_ALLOWED_EMAIL_DOMAINS`.

502 do Nginx:

- Verificar o estado do container backend.
- Inspecionar os logs do backend.
- Confirmar que o upstream do Nginx aponta para o serviço backend.

Emails não enviados:

- Verificar host SMTP, porta, TLS, utilizador, palavra-passe e `DEFAULT_FROM_EMAIL`.
- Verificar rate limits do provider ou políticas de remetente bloqueado.

Erros de ligação à base de dados:

- Confirmar que os valores `DJANGO_DB_*` e `POSTGRES_*` coincidem.
- Confirmar que o serviço `db` está saudável.
- Verificar o espaço em disco no volume da base de dados.
