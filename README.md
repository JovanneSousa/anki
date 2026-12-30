# Anki Flashcards Telegram Bot (Gemini + genanki)

Bot de Telegram em Python que transforma materiais de estudo (`.pdf`, `.md`, `.txt` ou texto direto) em baralhos Anki `.apkg` com cards **Básico** e **Cloze Deletion**, usando Structured Outputs da API do Gemini.

## Estrutura do Projeto

```text
.
├── prompts/
│   ├── criteria.md         # System Prompt editável com critérios de geração
│   └── edital_bacen.md     # Edital de referência do BACEN para classificação automática
├── src/
│   ├── anki_builder.py          # Empacotamento .apkg (IDs determinísticos + CSS claro/escuro)
│   ├── ankiconnect_service.py   # Envio direto para AnkiConnect + sync automático AnkiWeb
│   ├── bot.py                   # Bot Telegram assíncrono (Long Polling + whitelist)
│   ├── config.py                # Carregamento e validação das variáveis de ambiente
│   ├── gemini_service.py        # Integração com google-genai (PDF/MD/TXT/texto)
│   └── schemas.py               # Schemas Pydantic para Structured Outputs
├── .env.example
├── Dockerfile
├── docker-compose.yml           # Stack completo para Dokploy (Bot + Anki Desktop/AnkiConnect)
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

### Modo 1 — Somente Bot (gera `.apkg` no Telegram)
1. No **Dokploy**, crie uma **Application** conectada a este repositório.
2. Em **General → Build Type**, selecione **Dockerfile** (`Dockerfile`).
3. Em **Environment**, configure `TELEGRAM_BOT_TOKEN`, `TELEGRAM_ALLOWED_USER_ID`, `GEMINI_API_KEY`, `GEMINI_MODEL=gemini-2.5-flash` e `DEFAULT_DECK_NAME=auto`.
4. Clique em **Deploy** (não é necessário expor porta HTTP).

### Modo 2 — Stack Completo com Importação e Sync Automáticos (AnkiConnect + AnkiWeb)
1. No **Dokploy**, crie um serviço do tipo **Compose** apontando para este repositório (`docker-compose.yml`).
2. Em **Environment**, configure todas as variáveis do `.env.example` (incluindo `ANKI_CONNECT_URL=http://anki-desktop:8765`, `ANKI_WEB_USER` e `ANKI_WEB_PASSWORD`).
3. Em **Domains**, adicione um domínio apontando para o serviço `anki-desktop` na porta **3000** (apenas para a configuração inicial) e faça **Deploy**.
4. Acesse a Web UI do Anki no navegador (com `ANKI_WEB_USER` / `ANKI_WEB_PASSWORD`) e faça o setup **uma única vez**:
   - Clique em **Sincronizar** e faça login na sua conta do **AnkiWeb**.
   - Vá em **Ferramentas → Extensões (Add-ons) → Obter extensões** e instale o **AnkiConnect** (código `2055492159`).
   - Selecione **AnkiConnect → Configuração** e altere `"webBindAddress": "0.0.0.0"`.
   - Reinicie o container `anki-desktop` no Dokploy.
5. *(Opcional)* Remova o domínio da porta 3000 após concluir o setup — o bot continuará conversando com `anki-desktop:8765` pela rede interna.
6. Pronto! Ao enviar um PDF/texto no Telegram, o bot cria os cards, sincroniza com o **AnkiWeb** e eles aparecem automaticamente no **AnkiDroid** ao abrir o app. Se o AnkiConnect ficar offline, o bot faz fallback automático enviando o `.apkg`.
