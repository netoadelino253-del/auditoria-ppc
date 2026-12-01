# Sistema de Auditoria e Análise de Bibliografia de PPCs

Aplicação web em Python (Streamlit) que lê o ementário de um curso em PDF, valida as referências
bibliográficas, cruza com a base do acervo (JSON) e gera a planilha `.csv` e o relatório gerencial `.pdf`.

## Como executar

```bash
pip install -r requirements.txt
streamlit run app.py
```

Abra http://localhost:8501. Na tela, envie os dois arquivos e clique em **Processar arquivos**, ou use
**Usar arquivos de exemplo**.

## Navegação

O menu lateral (recolhido no celular) leva às seções: **Arquivos** (upload), **Painel** (indicadores e gráficos), **Referências**,
**Obras**, **Fora do acervo**, **Fora do padrão** e **Exportar**. As pesquisas ignoram acentos e
maiúsculas e aceitam várias palavras em qualquer ordem. Ao clicar em uma linha, abre a **ficha da obra**:
capa (do cadastro do acervo, Open Library, Minha Biblioteca ou Google Livros, via ISBN), registros
encontrados no acervo com exemplares e localização, disciplinas que citam a obra e a conferência
campo a campo do formato ABNT. Quando a obra está no acervo, a ficha mostra como ela está
cadastrada (modelo para corrigir a referência) e avisa se a edição citada não é a que existe no acervo.

**Situação do cruzamento.** Cada obra fica em uma de três situações: **Encontrado** (mesmo ISBN no
acervo), **A confirmar** (achada só por título e autor: pode ser outra edição ou um homônimo) ou
**Não encontrado**. Na aba **A confirmar**, a pessoa abre a ficha, confere a capa, a edição e o ano e
registra o resultado (Encontrado / A confirmar / Não encontrado) com uma observação. As conferências
atualizam o painel, as listas, o CSV e o PDF, e podem ser baixadas como diagnóstico em CSV. Ficam
guardadas enquanto a aba do navegador estiver aberta.

A aba **Disciplinas** mostra a bibliografia básica e a complementar de cada componente curricular,
com ✓ / ? / ✗ para a situação no acervo e ⚠ para referência fora do padrão.

Duas abas funcionam só com o acervo, sem ementário:
- **Acervo**: pesquisa nos 37 mil registros com filtros por formato e exemplares, em cartões com capa,
  dados, localização e referência ABNT; registros da mesma obra são agrupados.
- **Qualidade**: aponta problemas do cadastro (sem título, título no campo de autor, sem autor,
  ISBN inválido, sem ISBN, sem ano, físico sem localização), com lista para baixar em CSV.

## Histórico de análises

Cada cruzamento (ementário + acervo) é salvo automaticamente no **Histórico**, com nome, data, resumo e
as conferências feitas. Para cruzar outros arquivos, use **Nova análise** no menu: a análise atual
continua salva e pode ser reaberta, renomeada, comparada com as outras ou excluída.

O histórico fica no disco do servidor (pasta `.historico/`, ou a definida em `HISTORICO_DIR`) e é
compartilhado por quem usa o app. No Streamlit Community Cloud esse disco é apagado quando o app
reinicia; por isso cada análise pode ser baixada como **.zip** (ementário + acervo + conferências) e
reimportada depois em **Histórico → Importar uma análise salva**.

## Estrutura

```
app.py                    Interface web (upload, painel, filtros, downloads)
core/
  parser_pdf.py           Módulo A – extração das disciplinas e referências do PDF
  validador.py            Módulo B – validação dos campos mínimos (ABNT)
  acervo.py               Módulo C – leitura do JSON e busca no acervo (ISBN / título+autor)
  analise.py              Junta A+B+C, agrupa obras, calcula frequências e inconsistências, gera o CSV
  relatorio_pdf.py        Módulo D – relatório gerencial em PDF
  historico.py            Histórico de análises (salvar, abrir, renomear, excluir, exportar/importar .zip)
  texto.py                Utilitários (normalização de texto, ISBN-10/13, dígito verificador)
assets/style.css          Tema visual (chumbo + laranja)
assets/fonts/             Fonte DejaVu Sans usada no PDF (acentos)
dados_exemplo/            Ementário de Engenharia Mecânica + acervo da biblioteca (37.820 registros)
```

## Como funciona

**Módulo A – Parser do PDF.** O `pdfplumber` lê cada linha do PDF com sua posição horizontal (x).
Cabeçalhos e rodapés repetidos são descartados. Uma máquina de estados reconhece
`Componente Curricular` (a próxima linha é o nome da disciplina), `BIBLIOGRAFIA BÁSICA` e
`BIBLIOGRAFIA COMPLEMENTAR`. As referências são separadas pelo **recuo francês**: a primeira linha
fica na margem e as de continuação ficam recuadas. Isso também resolve as referências que atravessam
a quebra de página.

**Módulo B – Validação.** Cada referência é decomposta em
`AUTOR. Título. Edição. Local: Editora, Ano. Volume. ISBN.`

- *Problemas* tornam o formato inválido: autor fora do padrão, título ausente, falta de local,
  editora ou ano, ou ISBN com dígito verificador errado.
- *Alertas* são desvios leves que não invalidam a referência: `2ª edição` em vez de `2. ed.`,
  ISBN sem o rótulo, documento online sem `Disponível em:`.

**Módulo C – Acervo.** A busca é feita primeiro pelo ISBN (convertido para ISBN-13). Na falta dele,
por título e sobrenome do primeiro autor, com comparação aproximada (`rapidfuzz`). Por isso
variações de maiúsculas, acentos e subtítulo não impedem a localização.

**Módulo D – Saídas.**

- CSV com as colunas exigidas: Disciplina | Tipo de Bibliografia | Referência Extraída |
  Formato Válido? | Presente no Acervo? | Tipo de Acervo | Exemplares Físicos.
  Também há uma versão completa, com problemas, alertas e ISBN.
- PDF com o resumo, a frequência de citação de cada obra (número de disciplinas, citações como
  básica e como complementar) com a disponibilidade, e as listas de pendências.

## Formato do JSON do acervo

O sistema lê o formato exportado pela biblioteca, que é uma lista de registros com estes campos:

```json
{
  "TIPO_ACERVO": "FÍSICO",
  "TÍTULO": "Tubulações industriais:",
  "SUBTÍTULO": "materiais, projeto e desenho",
  "AUTOR (A)": "TELLES, Pedro Carlos da Silva.",
  "EDITORA/SELO": "Rio de Janeiro: LTC, 1982.",
  "ANO DE PUBLICAÇÃO": "",
  "ISBN": "ISBN 8521601794.",
  "EXEMPLARES": "1"
}
```

Também aceita nomes de campo alternativos (`titulo`, `autor`, `editora`, `ano`, `isbn`, `tipo`,
`exemplares`, ou em inglês `title`, `author`, `type`, `copies`). Quando o ano está vazio, ele é
lido do campo da editora. Títulos e subtítulos são unidos antes da comparação.
