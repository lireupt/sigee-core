# Guia de Staging - Reforço de Unicidade de Email

## Objetivo

Validar em staging o fluxo de limpeza de emails duplicados e o lançamento final de unicidade de `User.email` antes da promoção para produção.

## Pré-condições

- a base de dados de staging está atualizada
- o código da aplicação inclui:
  - comando de auditoria de duplicados
  - resolução assistida de duplicados
  - verificação de prontidão
  - normalização de email ao guardar
  - template de migração em `backend/users/migration_templates/0062_user_email_uniqueness_ready_and_constraint.py`
- o operador tem acesso à base de dados e consegue executar management commands do Django

## Passo 1 - Pré-verificações

Executar:

```bash
python manage.py audit_user_duplicates
python manage.py audit_internship_integrity
python manage.py audit_legacy_timesheets
```

Esperado:
- a auditoria de emails duplicados mostra zero duplicados ou uma lista finita para resolver
- a auditoria de integridade de estágios não mostra novas anomalias fatais
- a auditoria de folhas de horas legadas é apenas informativa

Parar e exigir revisão manual se:
- a saída de emails duplicados mostrar duplicados inesperados em grande volume
- a integridade de estágios mostrar relações quebradas de atribuição/registos diários
- os operadores não conseguirem identificar claramente o dono de um email duplicado

## Passo 2 - Classificar cada Email Duplicado

Para cada email duplicado:

```bash
python manage.py resolve_duplicate_users --email <email> --dry-run
```

A saída esperada inclui:
- `classification=...`
- `suggested_survivor_id=...`
- `selected_survivor_id=...`
- resumo de reatribuições
- bloqueios, se existirem

Pontos de decisão:
- `safe_merge_candidate` ou `shell_or_unused_duplicate`
  - avançar para aplicar se o sobrevivente sugerido fizer sentido
- `manual_review_required`
  - parar a resolução automática e escalar para revisão manual
- `blocked_conflict`
  - não aplicar automaticamente

## Passo 3 - Aplicar Apenas Casos Seguros

Para casos aprovados pelo operador:

```bash
python manage.py resolve_duplicate_users --email <email> --survivor-id <id> --apply
```

Esperado:
- a fusão é aplicada com sucesso
- os utilizadores perdedores são desativados e marcados como históricos
- as relações são reatribuídas ao sobrevivente

Parar e exigir revisão manual se:
- o comando recusar a aplicação
- o sobrevivente sugerido parecer errado
- a lista de reatribuições incluir titularidade operacional inesperada

## Passo 4 - Reauditoria

Executar:

```bash
python manage.py audit_user_duplicates
python manage.py check_user_email_uniqueness_ready
```

Esperado:
- a auditoria reporta zero emails normalizados duplicados
- a verificação de prontidão devolve sucesso:
  - `summary ready=True duplicate_emails=0`

Parar se:
- algum email duplicado permanecer
- a verificação de prontidão falhar

## Passo 5 - Promover o Template de Migração

Apenas depois de a verificação de prontidão passar:

1. copiar:
   - `backend/users/migration_templates/0062_user_email_uniqueness_ready_and_constraint.py`
2. para:
   - `backend/users/migrations/0062_user_email_uniqueness_ready_and_constraint.py`

Depois executar:

```bash
python manage.py migrate users 0062
```

Esperado:
- a pré-verificação da migração passa
- os emails são normalizados
- a restrição de unicidade é criada

Parar imediatamente se:
- a pré-verificação da migração falhar
- a migração levantar qualquer erro relacionado com duplicados

## Passo 6 - Testes de Fumo Pós-Migração

Executar por esta ordem:

1. `python manage.py audit_user_duplicates`
2. teste de login Google
3. teste de login de empresa com palavra-passe
4. teste de login escolar dev com palavra-passe
5. teste de aceitação de convite
6. teste de rejeição de duplicado no autorregisto de empresa
7. teste de rejeição de duplicado na criação administrativa/manual de utilizador
8. teste de fumo de acompanhamento aluno -> diretor no estágio

Esperado:
- nenhum email duplicado encontrado
- os fluxos de autenticação continuam a funcionar
- as tentativas de criação de duplicados falham de forma limpa
- o acompanhamento de estágios permanece intacto

## Go / No-Go

Go se:
- a auditoria de duplicados está limpa
- a verificação de prontidão passou antes da migração
- a migração teve sucesso
- os testes de fumo passaram

No-Go se:
- algum duplicado permanece
- algum fluxo de autenticação regride
- o comportamento de acompanhamento/progresso dos estágios muda inesperadamente
