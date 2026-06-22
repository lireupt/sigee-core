# Desenvolvimento

Este documento descreve o fluxo de desenvolvimento local do SIGEE.

## Estrutura do Projeto

```text
backend/   API Django, serviços de domínio, management commands, testes
frontend/  Aplicação Vue 3, router, stores, views, testes de frontend
deploy/    Compose de produção, template Nginx, integração Certbot
docs/      Documentação técnica genérica
```

## Preparação do Backend

```bash
cp backend/.env.example backend/.env
docker compose up --build
```

Executar comandos dentro do container backend:

```bash
docker compose exec web python manage.py migrate
docker compose exec web python manage.py createsuperuser
docker compose exec web python manage.py check
docker compose exec web pytest
```

Executar um módulo de testes específico:

```bash
docker compose exec web pytest users/tests/test_institutional_policy.py
```

## Preparação do Frontend

```bash
nvm use
cd frontend
pnpm install
pnpm run dev
```

Validação:

```bash
pnpm run typecheck
pnpm run test:integrity
pnpm run build
```

## URLs Locais

- Frontend: `http://localhost:5173/`
- API backend: `http://localhost:8000/api/`
- Administração Django: `http://localhost:8000/admin/`
- Documentação da API: `http://localhost:8000/api/docs/`

## Dados de Demonstração

Apenas para desenvolvimento local:

```bash
docker compose exec web python manage.py seed_dev_operational_data
```

O comando requer modo debug e cria utilizadores demo, cursos, empresas, estágios, atribuições e documentos de forma determinística.

## Comandos Docker Comuns

```bash
docker compose ps
docker compose logs -f web
docker compose logs -f db
docker compose exec web python manage.py shell
docker compose down
docker compose up -d
```

Para reconstruir após alterações em dependências ou Dockerfile:

```bash
docker compose up --build
```

## Notas de Desenvolvimento

- Manter ficheiros `.env` fora do Git.
- Preferir testes focados perto do comportamento alterado.
- Não alterar autenticação, JWT/cookies, provider, convites ou permissões sem âmbito explícito.
- Manter dados específicos da instituição em variáveis de ambiente ou dados de seed apenas para demo.
