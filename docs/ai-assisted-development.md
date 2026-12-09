# Utilização de Ferramentas de IA no Desenvolvimento

O SIGEE foi desenvolvido com o apoio de ferramentas de inteligência artificial generativa. Este documento declara essa utilização de forma transparente, conforme apresentado na defesa do projeto.

## Ferramentas utilizadas

| Ferramenta | Fornecedor | Utilização |
|---|---|---|
| ChatGPT (modelos GPT mais recentes disponíveis no serviço durante o desenvolvimento) | OpenAI | Desenho e esclarecimento da arquitetura, discussão de aspetos técnicos, análise de alternativas e apoio à documentação. |
| Claude Code (CLI no terminal) | Anthropic | Desenvolvimento assistido no terminal: implementação, refatoração, testes, revisão de código e operações de repositório. |

### Modelos Claude registados no histórico

Os commits assistidos pelo Claude Code incluem o trailer `Co-Authored-By`, que identifica o modelo usado. O histórico dos repositórios de origem regista os seguintes modelos:

- Claude Opus 5.5 (o mais usado)
- Claude Sonnet 5
- Claude Opus 5
- Claude Sonnet 4.6, Claude Sonnet 5.5 e Claude Haiku 5.5 (uso pontual)

Para consultar estes registos num repositório:

```bash
git log --format='%(trailers:key=Co-Authored-By,valueonly)' | sort | uniq -c
```

## Responsabilidade humana

- As decisões de arquitetura, de requisitos e de produto foram tomadas pelo autor.
- Todo o código produzido com apoio de IA foi revisto, testado e validado pelo autor antes de ser integrado.
- As ferramentas de IA funcionaram como assistentes e não como autores independentes. A responsabilidade pelo conteúdo do repositório é do autor.

## Dados e privacidade

As ferramentas de IA não receberam dados pessoais reais de alunos, tutores ou empresas. O desenvolvimento usou dados de demonstração e valores neutros (por exemplo, `escola.example`).
