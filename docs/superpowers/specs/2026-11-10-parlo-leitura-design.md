# Parlo: Módulo 3, Leitura (design)

Data: 2026-11-10
Status: decisões tomadas em conversa, aguardando revisão da spec escrita

## 1. Objetivo

Uma área de leitura com textos reais em inglês, de livros em domínio público. Ao passar o mouse
(ou tocar, no celular) sobre uma palavra, aparece o significado dela no contexto, em português.

### Lugar no roadmap

O roadmap passa a ser:

1. Tutor de conversação (pronto).
2. Produção escrita (spec `2026-11-10-parlo-producao-escrita-design.md`).
3. **Leitura (esta spec).**
4. Repetição espaçada.
5. Pronúncia.

A leitura é implementada depois da escrita, com plano próprio. Os dois módulos não dependem um
do outro.

### Critérios de sucesso

- Qualquer pessoa, com ou sem login, abre um livro, escolhe uma página e lê.
- Passar o mouse sobre uma palavra mostra o significado no contexto em português, a forma base
  e a classe gramatical. Se a palavra estiver no dataset Oxford, mostra também IPA, nível e
  definição em inglês.
- Ler não gera chamada ao LLM: os significados são calculados uma vez, na importação.
- Cada texto credita autor, título e Project Gutenberg, com link para a página do livro.

## 2. Decisões tomadas

| Tema | Decisão |
|---|---|
| Fonte dos textos | Project Gutenberg (domínio público), lista curada e versionada em `backend/readings.yaml` |
| Busca de livros | Download direto do `.txt` em gutenberg.org pelo CLI; sem skill nem API de terceiros (o Gutendex estava fora do ar no teste) |
| Significados | Pré-calculados na importação por `llm.structured`, um glossário por página, em português e no contexto |
| Custo na leitura | Zero: leitura só consulta o banco |
| Palavras muito comuns | Uma lista fixa de palavras funcionais (artigos, preposições, pronomes) fica sem glossário |
| Dataset Oxford | Palavras do dataset ganham destaque sutil e dados extras no tooltip |
| Acesso | Público, sem login e sem cookie de demo |
| Onde parou | Última página lida por livro guardada no `localStorage` do navegador |
| Celular e teclado | Toque abre o tooltip; a lista "Vocabulário desta página" no fim da página atende teclado e leitor de tela |
| Evals | Casos de palavras ambíguas no contexto ("bank" de rio ou de dinheiro) |

## 3. Livros iniciais

Três por nível. IDs conferidos em gutenberg.org em 2026-11-10.

| Nível | ID | Livro |
|---|---|---|
| beginner | 19994 | The Aesop for Children (Aesop) |
| beginner | 2591 | Grimms' Fairy Tales (Jacob e Wilhelm Grimm) |
| beginner | 1597 | Andersen's Fairy Tales (H. C. Andersen) |
| intermediate | 11 | Alice's Adventures in Wonderland (Lewis Carroll) |
| intermediate | 16 | Peter Pan (J. M. Barrie) |
| intermediate | 1661 | The Adventures of Sherlock Holmes (Arthur Conan Doyle) |
| advanced | 46 | A Christmas Carol (Charles Dickens) |
| advanced | 1342 | Pride and Prejudice (Jane Austen) |
| advanced | 174 | The Picture of Dorian Gray (Oscar Wilde) |

O nível indica a dificuldade relativa entre os livros da lista, não uma classificação oficial.
Textos clássicos têm vocabulário antigo; o glossário no contexto existe justamente para isso.

### Formato de `readings.yaml`

```yaml
- id: alice
  gutenberg_id: 11
  title: Alice's Adventures in Wonderland
  author: Lewis Carroll
  level: intermediate
  section_pattern: '^CHAPTER [IVXLC]+\.'   # início de cada capítulo ou conto
  max_sections: 3                          # quantos capítulos importar
```

`max_sections` limita o volume importado (e o custo do glossário). Ampliar é mudar o número e
rodar o CLI de novo.

## 4. Importação

### 4.1 Textos (`parlo import-readings`)

1. Para cada livro do YAML, baixa `https://www.gutenberg.org/cache/epub/{id}/pg{id}.txt` com
   User-Agent identificado e pausa de 2 segundos entre downloads.
2. Confere que o cabeçalho `Title:` do arquivo bate com o título do YAML; se não bater, aborta
   aquele livro com erro claro.
3. Remove o cabeçalho e o rodapé do Gutenberg (tudo fora de `*** START OF` e `*** END OF`).
4. Divide em seções pelo `section_pattern` e guarda as primeiras `max_sections`.
5. Divide cada seção em páginas de cerca de 400 palavras, sempre em fronteira de parágrafo.
6. Grava com upsert por `(book_id, section, page)`. Rodar de novo não duplica nada. Uma página
   cujo texto mudou perde o glossário antigo.

Os textos não ficam no git: são baixados na importação, como o CSV do dataset.

### 4.2 Glossário (`parlo gloss-readings`)

1. Para cada página sem glossário, extrai as formas distintas (regra da seção 4.3), menos as
   palavras funcionais.
2. Chamadas `llm.structured` por página, em lotes de no máximo 100 formas (o texto da página vai em
   todos os lotes); as entradas de todos os lotes são gravadas juntas. O schema:

   ```
   PageGlossary
     entries: list[GlossEntry]
   GlossEntry
     form: str          # a forma como aparece na página, normalizada
     lemma: str         # forma base ("ran" -> "run")
     pos: str           # classe gramatical, em português ("verbo", "substantivo")
     meaning_pt: str    # significado neste texto, curto (até 60 caracteres)
   ```

3. Entradas cuja `form` não está na lista pedida são descartadas; formas sem entrada ficam sem
   glossário (o tooltip mostra só os dados do dataset, se houver).
4. `word_id` é ligado quando `form` ou `lemma` existe em `words`.
5. Usa o modelo da demo (o mais barato), configurável por `PARLO_GLOSS_MODEL`. O uso vai para
   `llm_usage` com `owner_kind = owner` e `session_id` nulo.
6. JSON inválido: uma nova tentativa; se falhar de novo, a página fica sem glossário e o comando
   informa no final. Rodar de novo processa só as páginas que faltam.
7. O comando imprime o custo estimado antes de começar e pede confirmação (`--yes` pula).

### 4.3 Normalização de palavras

Mesma regra no backend (Python) e no frontend (TypeScript), testada com o mesmo arquivo de
casos (`shared/word-normalization-cases.json`):

- Palavra: sequência de letras, com apóstrofo ou hífen interno (`don't`, `well-known`).
- Forma normalizada: minúsculas; apóstrofo tipográfico (’) vira apóstrofo reto.
- Números e pontuação não são palavras.

## 5. Dados (migração própria do módulo)

- **`reading_books`**: `id` (o `id` do YAML), `gutenberg_id`, `title`, `author`, `level`.
- **`reading_pages`**: `id`, `book_id` (FK cascata), `section`, `page`, `section_title`,
  `text`, `content_hash`. Único em `(book_id, section, page)`.
- **`reading_glosses`**: `page_id` (FK cascata), `form`, `lemma`, `pos`, `meaning_pt`,
  `word_id` (nulo se não estiver no dataset). Chave primária `(page_id, form)`.

## 6. Backend

### 6.1 Módulo novo `reading`

| Unidade | Responsabilidade |
|---|---|
| `reading/catalog.py` | Carrega e valida `readings.yaml` |
| `reading/gutenberg.py` | Download, conferência do título, remoção do cabeçalho e rodapé |
| `reading/paging.py` | Divisão em seções e páginas |
| `reading/words.py` | Normalização e lista de palavras funcionais |
| `reading/glossary.py` | Prompt, chamada ao LLM, validação e gravação do glossário |
| `reading/repository.py` | Consultas de livros, páginas e glossários |

### 6.2 API (pública, só leitura)

| Método e rota | Função |
|---|---|
| `GET /api/readings` | Livros por nível, com número de páginas |
| `GET /api/readings/{book_id}/pages/{n}` | Página `n` (contada de 1): parágrafos, título da seção, glossário da página, total de páginas e crédito |

O glossário vem como um mapa `form -> {lemma, pos, meaning_pt, word?}`, em que `word` traz
`ipa`, `level` e `definition` do dataset. Respostas com `Cache-Control` público de 1 hora.

## 7. Frontend

- **`/leitura`:** livros agrupados por nível, com autor e número de páginas. Link "Continuar" para
  a última página lida, quando houver.
- **`/leitura/:bookId/:page`:** o texto com tipografia confortável para leitura longa.
  - Cada palavra com glossário reage ao hover com um tooltip discreto (sem animação além de um
    fade curto, desligado com `prefers-reduced-motion`).
  - Toque abre e fecha o tooltip no celular.
  - Palavras do dataset Oxford têm sublinhado pontilhado.
  - Navegação Anterior / Próxima e indicador "página 3 de 12".
  - "Vocabulário desta página" no fim: lista de palavras e significados, acessível por teclado
    e leitor de tela.
  - Crédito no rodapé do texto: autor, título, "Fonte: Project Gutenberg" com link para a página
    do livro (`https://www.gutenberg.org/ebooks/{id}`).
- Link "Leitura" na navegação do topo, visível para todos.
- A página de Termos ganha um parágrafo sobre a origem e o domínio público dos textos.

## 8. Tratamento de erros

| Falha | Comportamento |
|---|---|
| Download falha ou título não bate | O livro é pulado com erro claro; os outros continuam |
| `section_pattern` não encontra seções | Erro claro para aquele livro (padrão errado no YAML) |
| Glossário falha numa página | Página publicada sem glossário; o comando lista as páginas que faltam |
| Página pedida não existe | 404 |
| Palavra sem glossário | Sem tooltip (ou só dados do dataset, se houver) |

## 9. Testes e qualidade

- **Backend:** remoção de cabeçalho e rodapé e divisão em páginas com arquivos de exemplo
  pequenos versionados em `tests/data` (sem rede nos testes); conferência de título;
  idempotência da importação e glossário invalidado quando o texto muda; glossário com LLM Fake
  (entradas extras descartadas, formas faltando, JSON inválido, ligação com `words`); rotas da
  API.
- **Normalização:** o mesmo arquivo de casos roda no pytest e no Vitest.
- **Evals:** casos de palavras ambíguas no contexto, medindo se `meaning_pt` acerta o sentido.
- **Frontend:** Vitest no tooltip (hover, toque, palavra sem glossário, destaque do dataset) e
  na lista de vocabulário; Playwright e2e abrindo um livro e lendo um significado, com dados de
  teste importados no backend do e2e.

## 10. Fora do escopo

- Busca livre de livros pelo usuário dentro do app.
- Áudio do texto (fica para o módulo de pronúncia).
- Salvar palavras para revisão (fica para o módulo de repetição espaçada, que poderá usar os
  glossários).
- Perguntas de compreensão sobre o texto.
- Textos fora do Project Gutenberg.
