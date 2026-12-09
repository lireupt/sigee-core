# SIGEE

O SIGEE é uma plataforma genérica de gestão de estágios para escolas, entidades formadoras, empresas e alunos. Centraliza o ciclo operacional dos estágios: configuração institucional, anos letivos, cursos, alunos, empresas, ofertas de estágio, atribuições, acompanhamento diário, documentos, notificações e avaliação final.

O projeto foi concebido para ser configurado por instituição através de variáveis de ambiente e definições institucionais persistidas. A configuração predefinida usa valores neutros de demonstração, como `escola.example` e `sigee.example`.

## Funcionalidades Principais

- Configuração institucional de nome, domínio, marca, contactos de suporte e URLs públicas.
- Gestão de anos letivos com estados ativo, planeado e fechado.
- Fluxos por perfil para alunos, diretores de curso, super diretores, empresas, tutores de empresa e administradores da plataforma.
- Integração inicial por convite para utilizadores escolares e empresas.
- Catálogo de empresas, autorização por curso, ofertas de estágio, candidaturas e atribuições.
- Registos diários, evidências, modelos de documentos, acompanhamento operacional e avaliação final.
- Eventos de auditoria, notificações, limitação de pedidos, bloqueio de conta em endpoints de palavra-passe e definições de segurança para produção.

## Arquitetura

- API backend: Django, Django REST Framework, PostgreSQL, SimpleJWT, django-allauth, dj-rest-auth.
- Frontend: Vue 3, Vite, Vue Router, TypeScript, Nuxt UI for Vue, Vitest.
- Execução: Docker Compose para desenvolvimento local e produção.
- Camada de entrada em produção: Nginx, Gunicorn, Certbot/Let's Encrypt, Redis para cache partilhada.

## Requisitos

- Docker e Docker Compose.
- Node.js `>=22.12.0`.
- pnpm `10.32.1`.
- Base de dados compatível com PostgreSQL, fornecida por Compose por predefinição.
- Credenciais SMTP para envio de email.
- Credenciais Google OAuth se `AUTH_PROVIDER=google`.

## Arranque Rápido

Backend:

```bash
cp backend/.env.example backend/.env
docker compose up --build
docker compose exec web python manage.py migrate
docker compose exec web python manage.py createsuperuser
docker compose exec web python manage.py check
```

Frontend:

```bash
nvm use
cd frontend
pnpm install
pnpm run dev
```

URLs locais predefinidos:

- API backend: `http://localhost:8000/api/`
- Administração Django: `http://localhost:8000/admin/`
- Documentação da API: `http://localhost:8000/api/docs/`
- Frontend: `http://localhost:5173/`

## Validação

```bash
docker compose exec web python manage.py check
docker compose exec web pytest

cd frontend
pnpm run typecheck
pnpm run test:integrity
pnpm run build
```

## Documentação

- [Guia de Instalação](docs/installation-runbook.md)
- [Configuração](docs/configuration.md)
- [Autenticação](docs/authentication.md)
- [Desenvolvimento](docs/development.md)
- [Operações](docs/operations.md)
- [Extração do Repositório](docs/repository-extraction.md)
- [Utilização de Ferramentas de IA](docs/ai-assisted-development.md)

## Notas de Segurança

As implantações em produção devem usar `DEBUG=false`, chaves secretas fortes, hosts permitidos/CORS/CSRF estritos, HTTPS, cookies seguros, HSTS, armazenamento privado de media e credenciais SMTP/OAuth fornecidas fora do Git.

Não fazer commit de ficheiros `.env`, builds geradas, uploads de media, dumps de base de dados, material de tese, notas de implantação institucionais ou documentos académicos privados.
