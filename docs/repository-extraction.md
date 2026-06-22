# Extração do Repositório

Este documento descreve como criar um novo repositório SIGEE genérico com histórico limpo.

## Objetivo

O repositório genérico deve conter apenas o código reutilizável do produto e documentação técnica genérica. Não deve conter histórico específico de instituições, material de dissertação académica, notas privadas de implantação, arquivos gerados ou segredos locais.

## Excluir do Repositório Genérico

- `docs/thesis-support/`
- `docs/thesis-support.zip`
- documentos privados de tese ou académicos
- runbooks de implantação específicos de instituições
- ficheiros `.env` locais
- uploads de media
- dumps de base de dados
- outputs gerados de build frontend/backend

## Lista de Verificação Antes da Exportação

Executar:

```bash
git status
find docs -maxdepth 3 -type f | sort
git grep -n -i "aesilves\\|aesestagios\\|agrupamento de escolas de silves\\|escola.example\\|sigee.example\\|silves\\|algarve\\|faro\\|portim\\|helder" -- .
```

As correspondências esperadas devem limitar-se a:

- nomes de cifras TLS como `AES128`/`AES256`;
- falsos positivos dentro de palavras genéricas como `infraestrutura`;
- `escola.example` / `sigee.example` em testes e configuração predefinida, pois são valores demo genéricos e não específicos de uma instituição.

## Exportação com Histórico Limpo

A partir do repositório de origem:

```bash
git switch product/generic-sigee-base
git status
git archive --format=tar HEAD | mkdir -p /tmp/sigee-generic && tar -x -C /tmp/sigee-generic
```

Criar o novo repositório:

```bash
cd /tmp/sigee-generic
git init
git add .
git commit -m "Initial generic SIGEE codebase"
git branch -M main
git remote add origin <NEW_REPO_URL>
git push -u origin main
```

## Porquê Histórico Limpo

Um commit inicial limpo evita transportar histórico de commits específico de instituições para o repositório genérico do produto. Também torna a manutenção pública futura mais simples: o primeiro commit passa a ser a base genérica, não uma cronologia de desenvolvimento académico ou institucional.

Usar `git filter-repo` apenas se preservar histórico selecionado for um requisito rígido. Para uma base pública genérica, `git archive` mais um commit inicial novo é mais simples e seguro.
