# Anki Flashcards Telegram Bot (Gemini + genanki)

Bot de Telegram em Python que transforma materiais de estudo (`.pdf`, `.md`, `.txt` ou texto direto) em baralhos Anki `.apkg` com cards **Básico** e **Cloze Deletion**, usando Structured Outputs da API do Gemini.

## Estrutura do Projeto

```text
.
├── prompts/
│   ├── criteria.md         # System Prompt editável com critérios de geração
│   └── edital_bacen.md     # Edital de referência do BACEN para classificação automática
├── src/
│   ├── anki_builder.py     # Empacotamento .apkg (IDs determinísticos + CSS claro/escuro)
│   ├── bot.py              # Bot Telegram assíncrono (Long Polling + whitelist)
│   ├── config.py           # Carregamento e validação das variáveis de ambiente
│   ├── gemini_service.py   # Integração com google-genai (PDF/MD/TXT/texto)
│   └── schemas.py          # Schemas Pydantic para Structured Outputs
├── .env.example
├── Dockerfile
└── requirements.txt
```

## Como Usar no Telegram

- `/start` ou `/help`: exibe instruções e o modo/baralho atual.
- `/deck auto`: ativa a **classificação automática** de cada card nas 12 disciplinas do edital do BACEN (padrão).
- `/deck Categoria::Subcategoria`: fixa um baralho manual na sessão (suporta sub-baralhos com `::`).
- **Enviar arquivo (`.pdf`, `.md`, `.txt`)**: gera o `.apkg`. Sem legenda, classifica automaticamente pelo edital (inclusive materiais multidisciplinares no mesmo `.apkg`); com legenda, sobrescreve o baralho para aquele envio.
- **Enviar texto longo**: gera o `.apkg` usando o modo atual da sessão.

> Edições em `prompts/criteria.md` e `prompts/edital_bacen.md` são lidas a cada requisição.

## Rodar Localmente

1. Crie o ambiente virtual e instale as dependências:
   ```bash
   python -m venv .venv
   source .venv/bin/activate  # Linux/macOS
   # .venv\Scripts\activate   # Windows PowerShell
   pip install -r requirements.txt
   ```

2. Configure o arquivo `.env`:
   ```bash
   cp .env.example .env
   ```
   Preencha `TELEGRAM_BOT_TOKEN`, `TELEGRAM_ALLOWED_USER_ID` e `GEMINI_API_KEY`.

3. Execute o bot:
   ```bash
   python -m src.bot
   ```

## Deploy no Dokploy

1. Suba este repositório para o GitHub/GitLab.
2. No painel do **Dokploy**, crie um novo serviço do tipo **Application**.
3. Conecte o repositório e selecione o método de build **Dockerfile** (caminho `./Dockerfile`).
4. Em **Environment**, adicione as variáveis definidas no `.env.example`:
   - `TELEGRAM_BOT_TOKEN`
   - `TELEGRAM_ALLOWED_USER_ID`
   - `GEMINI_API_KEY`
   - `GEMINI_MODEL` (ex: `gemini-2.5-flash`)
   - `DEFAULT_DECK_NAME` (`auto` para classificar automaticamente pelo edital do BACEN)
5. Não é necessário expor nenhuma porta HTTP (o bot usa **Long Polling**).
6. Clique em **Deploy** e acompanhe a inicialização na aba **Logs**.
