# Guia de Produção - Reforço de Unicidade de Email

## Objetivo

Promover a unicidade final de `User.email` em produção apenas depois de staging já ter validado a mesma sequência de limpeza e migração.

## Pré-condições Obrigatórias

- lançamento de staging concluído com sucesso
- plano de limpeza de duplicados revisto pelos operadores responsáveis
- procedimento de backup/restauro da base de dados confirmado
- janela de release aprovada
- engenheiro responsável e operador disponíveis durante o lançamento

## Critérios Go / No-Go Antes de Qualquer Alteração em Produção

Go apenas se todos forem verdadeiros:
- a migração de staging teve sucesso
- os testes de fumo de staging passaram
- o inventário de duplicados de produção foi revisto
- todos os casos `manual_review_required` e `blocked_conflict` estão resolvidos
- o responsável pelo rollback está atribuído

No-Go se algum for verdadeiro:
- permanecem emails duplicados por resolver
- a escolha do sobrevivente é incerta em qualquer conjunto duplicado de produção
- não existe backup recente verificado
- os fluxos de autenticação/convite estão instáveis

## Passo 1 - Backup e Confirmação da Janela de Release

Antes de tocar em dados:

- confirmar que existe um backup recente da base de dados de produção
- confirmar que os passos de rollback estão documentados e atribuídos
- confirmar que não está em execução nenhuma operação concorrente de importação manual de utilizadores ou manutenção de identidades

## Passo 2 - Auditorias Pré-Lançamento

Executar:

```bash
python manage.py audit_user_duplicates
python manage.py audit_internship_integrity
python manage.py audit_legacy_timesheets
```

Esperado:
- a auditoria de duplicados corresponde ao conjunto de resolução revisto
- não existem regressões de integridade inesperadas

Parar se:
- surgiram novos duplicados desde a aprovação
- problemas de integridade sugerem instabilidade de dados mais ampla

## Passo 3 - Resolver Apenas Casos Seguros Aprovados

Para cada duplicado aprovado para resolução automática:

```bash
python manage.py resolve_duplicate_users --email <email> --dry-run
python manage.py resolve_duplicate_users --email <email> --survivor-id <id> --apply
```

Verificações do operador antes de aplicar:
- o sobrevivente selecionado corresponde ao plano revisto
- os utilizadores perdedores são contas vazias ou claramente secundárias
- a lista de reatribuições é esperada
- não existem bloqueios

É obrigatória aprovação manual antes de qualquer `--apply` em produção.

## Passo 4 - Resolução Manual de Casos Não Seguros

Não promover a migração enquanto algum destes permanecer:
- `manual_review_required`
- `blocked_conflict`

A revisão manual deve confirmar:
- qual é a conta sobrevivente
- que relações são movidas
- se algum registo histórico deve permanecer intocado

## Passo 5 - Gate Final de Prontidão

Executar:

```bash
python manage.py audit_user_duplicates
python manage.py check_user_email_uniqueness_ready
```

Gate go de produção:
- a auditoria de duplicados devolve zero
- a verificação de prontidão devolve `ready=True`

Se algum falhar:
- parar o lançamento
- não promover o template da migração

## Passo 6 - Promover e Aplicar a Migração

Apenas depois de decisão go explícita:

1. copiar:
   - `backend/users/migration_templates/0062_user_email_uniqueness_ready_and_constraint.py`
2. para:
   - `backend/users/migrations/0062_user_email_uniqueness_ready_and_constraint.py`
3. executar:

```bash
python manage.py migrate users 0062
```

Esperado:
- a pré-verificação da migração passa
- a normalização de email é executada
- a restrição final de unicidade é adicionada

Parar imediatamente se:
- a migração falhar a própria pré-verificação de prontidão
- ocorrer qualquer erro de schema/dados

## Passo 7 - Validação Imediata Pós-Migração

Executar por esta ordem:

1. `python manage.py audit_user_duplicates`
2. validação de login Google
3. validação de login de empresa com palavra-passe
4. validação de login escolar dev com palavra-passe
5. validação de aceitação de convite
6. validação de autorregisto de empresa
7. validação de rejeição de criação administrativa/manual com email duplicado
8. teste de fumo de acompanhamento canónico de estágios

Esperado:
- não existem emails duplicados
- os fluxos de autenticação e convite têm comportamento normal
- a criação de duplicados é rejeitada de forma limpa
- o acompanhamento de estágios não é afetado

## Lembretes de Rollback

- se a pré-verificação da migração falhar, nenhuma alteração de schema foi aplicada
- se a validação pós-migração falhar:
  - pausar o lançamento
  - reverter em conjunto a implantação e a migração da base de dados
- não recriar manualmente utilizadores duplicados depois de a unicidade estar ativa
- investigar e corrigir o fluxo que falhou antes de repetir o lançamento
