# Preparação da Unicidade de Email

`User.email` ainda não é único ao nível da base de dados porque os conjuntos de dados reais já contêm emails duplicados. O sistema está a ser preparado para uma restrição única futura, mas essa restrição **não** deve ser aplicada antes da limpeza.

## Classificação Atual de Duplicados

Quando forem detetados emails duplicados, classificá-los num destes grupos:

1. Candidato seguro a fusão
- apenas um utilizador ativo deve sobreviver
- a linha perdedora não tem histórico de palavra-passe/login com valor
- os perfis são compatíveis ou uma das linhas está efetivamente vazia
- as relações podem ser reatribuídas em segurança

2. Duplicado operacional ambíguo
- existe mais do que um utilizador ativo
- várias linhas têm relações relevantes
- as linhas atravessam perfis diferentes, ou existem vários perfis
- requer revisão manual antes da fusão

3. Utilizador histórico vazio
- a linha de utilizador existe apenas devido a um caminho parcial de convite/registo/login
- sem perfil, matrícula, atribuição, perfil de empresa ou trilho de auditoria relevante
- normalmente pode ser desativada ou fundida na linha sobrevivente após revisão

4. Conflito bloqueado
- mais do que uma linha duplicada detém um perfil nuclear one-to-one
- ou linhas relevantes atravessam identidades operacionais conflituosas
- a fusão automática deve recusar e escalar para revisão manual

## Regras Preferenciais para o Sobrevivente

Preferir manter o utilizador que tem, por ordem:

1. atribuições de estágio aceites / registos diários / dias esperados
2. perfil de aluno ou empresa com uso operacional ativo
3. atividade válida de login/palavra-passe ou autenticação externa
4. convites ativos já aceites por esse utilizador
5. metadados de nome/perfil mais completos

Se estes sinais entrarem em conflito, exigir revisão manual em vez de fusão automática.

A ferramenta assistida de fusão implementa estas regras de forma conservadora:
- `shell_or_unused_duplicate`: todas as linhas perdedoras são vazias
- `safe_merge_candidate`: uma linha detém claramente os dados operacionais relevantes e as outras linhas só têm relações leves reatribuíveis
- `manual_review_required`: mais do que uma linha ainda parece ser uma identidade de login viável
- `blocked_conflict`: o conjunto duplicado contém perfis one-to-one/nucleares em conflito

## Relações que Devem Ser Revistas Durante a Fusão

- `StudentProfile.user`
- `DirectorProfile.user`
- `CompanyProfile.user`
- `StudentEnrollment.student_profile`
- `InternshipAssignment.enrollment`
- `InternshipDailyLog.student`
- `InternshipDailyLog.director`
- `InternshipDailyLogEntry.reviewed_by`
- notificações, eventos de auditoria/domínio, eventos de login, tokens de reposição de palavra-passe

## Guardrails Já Adicionados

- O login Google recusa agora identidades ambíguas com email duplicado.
- O login de empresa com palavra-passe recusa agora identidades ambíguas com email duplicado.
- A aceitação de convite/registo de empresa recusa agora identidades ambíguas com email duplicado.
- O autorregisto de empresa rejeita agora a criação de novas contas com email existente.

## Sequência de Migração Recomendada

1. Executar `audit_user_duplicates`.
2. Executar `resolve_duplicate_users --email <email> --dry-run` para cada conjunto duplicado.
3. Aplicar apenas os casos seguros com `--survivor-id <id> --apply`.
4. Resolver manualmente duplicados ambíguos ou bloqueados.
5. Executar `check_user_email_uniqueness_ready`.
6. Reexecutar `audit_user_duplicates` até não existirem duplicados.
7. Adicionar a restrição final de unicidade na base de dados em `User.email`.

## Migração Final de Unicidade

A migração final protege-se intencionalmente:

- verifica emails duplicados normalizados (`trim + lower`)
- aborta se ainda existir algum email normalizado duplicado
- normaliza emails persistidos para minúsculas antes de adicionar a restrição
- impõe unicidade sem diferenciar maiúsculas/minúsculas para emails não vazios

Os operadores devem executar manualmente a verificação de prontidão antes de aplicar a migração. A proteção da migração é uma última rede de segurança, não o processo principal de lançamento.

## Lista de Verificação Pós-Migração

Ordem recomendada para testes de fumo:

1. `python manage.py audit_user_duplicates`
2. `python manage.py check_user_email_uniqueness_ready`
3. aplicar a migração de unicidade
4. reexecutar `audit_user_duplicates`
5. validar login Google
6. validar login de empresa com palavra-passe
7. validar login escolar dev com palavra-passe
8. validar fluxos de aceitação de convite
9. validar autorregisto de empresa
10. validar criação administrativa/manual de utilizadores
11. validar que os comandos de resolução de duplicados já reportam zero duplicados

Verificações funcionais após a migração:

- o login Google com um utilizador existente continua a iniciar sessão corretamente
- o login de empresa com palavra-passe continua a funcionar para empresas aprovadas
- o login escolar dev com palavra-passe continua a funcionar para contas de teste suportadas
- a aceitação de convite de empresa continua a criar/associar o utilizador correto
- a aceitação de convite escolar continua a criar/associar o utilizador correto
- o autorregisto de empresa continua a rejeitar um email já existente
- a criação de utilizadores por plataforma/admin falha de forma limpa em email duplicado

Notas de rollback:

- se a migração falhar durante a pré-verificação, nenhuma alteração de schema foi aplicada
- se a validação de autenticação pós-migração falhar, reverter em conjunto a implantação e a migração da base de dados
- não reintroduzir manualmente utilizadores duplicados depois de a restrição estar ativa; investigar antes o fluxo que falhou
