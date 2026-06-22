# Lista de Verificação Pós-Lançamento

## Identidade e Autenticação

- [ ] `python manage.py audit_user_duplicates` devolve zero duplicados
- [ ] o login Google funciona para uma conta existente
- [ ] o login com palavra-passe de empresa funciona para uma conta de empresa aprovada
- [ ] o login escolar dev com palavra-passe funciona para contas de teste suportadas
- [ ] a ambiguidade de login por email duplicado já não existe nos dados em execução

## Convites e Registo

- [ ] a aceitação de convite de empresa funciona
- [ ] a aceitação de convite de escola/aluno funciona
- [ ] o autorregisto de empresa continua a funcionar para um email completamente novo
- [ ] o autorregisto de empresa rejeita de forma limpa um email já existente

## Administração / Criação Manual

- [ ] a criação administrativa/manual de utilizadores continua a funcionar para um email único
- [ ] a criação administrativa/manual de utilizadores falha de forma limpa para um email existente

## Acompanhamento de Estágios

- [ ] o aluno consegue aceder ao fluxo canónico de registo diário
- [ ] o aluno consegue submeter ou editar uma entrada de registo diário
- [ ] o diretor consegue rever e aprovar a entrada
- [ ] o progresso é atualizado corretamente após aprovação
- [ ] a deteção de dias em falta continua a comportar-se corretamente

## Verificação Final de Confiança

- [ ] o comando de prontidão continua a passar
- [ ] não existem erros inesperados de autenticação ou identidade nos logs após o lançamento
