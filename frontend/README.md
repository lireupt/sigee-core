# Frontend SIGEE

Frontend Vue 3 + Vite para a plataforma de gestão de estágios SIGEE.

## Preparação

```bash
pnpm install
```

## Servidor de Desenvolvimento

Iniciar o servidor de desenvolvimento em `http://localhost:5173`:

```bash
pnpm dev
```

O frontend espera o URL da API backend em `VITE_API_BASE_URL`. Usar `frontend/.env.example` como modelo local e manter ficheiros `.env` reais fora do Git.

## Validação

```bash
pnpm run typecheck
pnpm run test:integrity
pnpm run build
```

O projeto requer Node `>=22.12`, conforme declarado em `package.json`.

## Áreas por Perfil

- `/student/*`: áreas de registo diário e atribuições do aluno.
- `/director/*`: âmbito operacional do diretor.
- `/super-director/*`: âmbito global/ano letivo do super diretor.
- `/company/*`: integração inicial, ofertas, atribuições e perfil da empresa.
- `/administrator/*`: administração da plataforma.

A navegação de empresas para diretores separa gestão operacional de descoberta:

- `/director/companies`: "Minhas empresas", para empresas no âmbito do diretor ou associadas.
- `/director/company-catalog`: "Catálogo de empresas", para consulta em modo leitura de empresas aprovadas já registadas no agrupamento e para pedir associação ao curso do diretor.

As ações de detalhe do catálogo abrem uma modal de consulta na própria página em vez de navegar para a vista de detalhe de gestão da empresa. Os pedidos de associação feitos a partir desta área ficam pendentes até aprovação do super diretor.

## Área da Empresa

A integração inicial da empresa é uma etapa temporária de configuração. Até os dados obrigatórios do perfil da empresa serem submetidos, os utilizadores da empresa são encaminhados para `/company/onboarding`; após a submissão, regressam a `/company/dashboard` para aguardar validação da escola e ativação anual. Depois de aprovada, ativa no ano letivo e autorizada para pelo menos um curso, a empresa opera a partir da área normal de empresa e as edições de dados a longo prazo acontecem em `/company/profile`.

O acompanhamento operacional da empresa inclui também `/company/assignments`, onde a empresa pode consultar, em modo leitura, os estágios ativos que lhe foram atribuídos. Esta área reutiliza os dados canónicos de atribuições de estágio e registos diários e não substitui a autoridade de revisão do diretor de curso.

## Build de Produção

```bash
pnpm build
pnpm preview
```
