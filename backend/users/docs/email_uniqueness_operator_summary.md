# Resolução de Emails Duplicados - Resumo para Operadores

## Significado das Classificações

### `safe_merge_candidate`

Significado:
- um utilizador é claramente a identidade operacional real
- as linhas duplicadas têm apenas relações leves ou que podem ser reatribuídas em segurança

O que pode ser feito:
- pode ser aplicado automaticamente com `resolve_duplicate_users --apply`

O que inspecionar antes de aplicar:
- id do utilizador sobrevivente sugerido
- se o sobrevivente detém a identidade real de aluno/empresa/diretor
- contagens de reatribuição mostradas no ensaio (`dry-run`)

### `shell_or_unused_duplicate`

Significado:
- a linha duplicada é essencialmente vazia
- normalmente está inativa, sem perfil relevante e sem titularidade operacional

O que pode ser feito:
- pode ser aplicado automaticamente com `resolve_duplicate_users --apply`

O que inspecionar antes de aplicar:
- a linha a remover não tem realmente perfil relevante nem histórico operacional
- o sobrevivente é claramente a conta real

### `manual_review_required`

Significado:
- mais do que uma linha ainda parece ser uma identidade de utilizador viável
- por exemplo, várias contas ativas ou sinais de atividade em mais do que uma linha

O que pode ser feito:
- não aplicar automaticamente
- o operador tem de decidir manualmente o sobrevivente

Evidência a inspecionar:
- estado ativo
- último login
- possibilidade de usar palavra-passe
- notificações/eventos de login
- contexto de perfil e titularidade
- se as duas linhas foram efetivamente usadas por pessoas diferentes

### `blocked_conflict`

Significado:
- existem identidades nucleares em conflito
- por exemplo, mais do que um `StudentProfile`, `CompanyProfile` ou `DirectorProfile`
- ou titularidade operacional conflituosa impede uma fusão segura

O que pode ser feito:
- a fusão automática não deve ser usada
- requer revisão manual e provavelmente um plano manual de reatribuição

Evidência a inspecionar:
- qual é o perfil que corresponde à conta operacional verdadeira
- que matrículas/atribuições/registos diários pertencem a cada pessoa
- se alguma linha deve ser mantida apenas como referência histórica

## O que Pode Ser Aplicado Automaticamente

A aplicação automática só é adequada para:
- `safe_merge_candidate`
- `shell_or_unused_duplicate`

E apenas quando:
- o ensaio (`dry-run`) não mostra bloqueios
- o sobrevivente sugerido é confirmado pelo operador

## O que Exige Sempre Revisão Manual

- `manual_review_required`
- `blocked_conflict`
- qualquer caso em que o sobrevivente sugerido pareça errado
- qualquer caso em que a reatribuição toque em relações operacionais inesperadas

## Evidência a Inspecionar Antes de Escolher um Sobrevivente

Verificar:
- tipo de perfil associado:
  - `StudentProfile`
  - `CompanyProfile`
  - `DirectorProfile`
- matrículas
- atribuições aceites
- registos diários
- relações de empresa
- responsabilidades escolares / memberships operacionais
- último login
- se a conta está ativa
- se tem estado de autenticação utilizável

Sinais preferenciais para o sobrevivente:
1. conta com atribuições aceites / registos diários / dias esperados
2. conta com o perfil real usado em operações
3. conta com atividade válida recente
4. conta já usada pelo acompanhamento canónico de estágios
5. linhas vazias devem perder
