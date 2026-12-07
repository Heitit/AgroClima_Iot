# AgroClima IoT

Estação meteorológica e monitoramento agroclimático com irrigação remota e automática.
Projeto do **Tema Integrador IV – Internet das Coisas** (ADS · UNIFACCAMP) · Autor: Heitor Antonio Marques Júnior.

Mede temperatura e umidade do ar (DHT22), umidade do solo e luminosidade (LDR) com um **ESP32 (simulado no Wokwi)**, envia os dados por **HTTP REST/JSON** a uma **API Flask** com banco **PostgreSQL**, e exibe tudo em um **dashboard web** responsivo que também liga/desliga a bomba (manual ou automático por limiar de umidade do solo).

```
Sensores → ESP32 → POST /api/leituras → API Flask → PostgreSQL → Dashboard (Chart.js)
Dashboard → POST /api/comandos → API → (ESP32 consulta /api/comandos/pendente) → Relé → Bomba
```

## Estrutura
| Pasta | Conteúdo |
|---|---|
| `backend/` | API Flask, modelos, regras de automação, dashboard (`templates/index.html`) e testes |
| `firmware/` | Código do ESP32 (`src/main.ino`) e circuito Wokwi (`diagram.json`) |
| `tools/simulador.py` | Simula o ESP32 sem Wokwi (para testar/demonstrar) |
| `docs/` | Relatório técnico e roteiro do vídeo |

## Como rodar o backend
Requisitos: Python 3.10+.
```bash
cd backend
python -m venv .venv && source .venv/bin/activate    # Windows: .venv\Scripts\activate
pip install -r requirements.txt
python app.py                                         # http://localhost:5000
```
Sem `DATABASE_URL`, usa SQLite (`agroclima.db`) — suficiente para testar. Para **PostgreSQL**:
```bash
docker compose up -d        # na raiz do projeto
export DATABASE_URL=postgresql+psycopg2://agroclima:agroclima@localhost:5432/agroclima
python app.py
```
As tabelas e os dados iniciais são criados na primeira execução.

**Credenciais de desenvolvimento:** `admin@agroclima.local` / `admin12345` e chave do dispositivo `agroclima-dev-key`.
**Troque-as** definindo `ADMIN_EMAIL`, `ADMIN_SENHA`, `DEVICE_API_KEY` e `SECRET_KEY` (veja `.env.example`) antes da primeira execução.

## Testar sem hardware
```bash
python tools/simulador.py            # em outro terminal, com o servidor rodando
```
Abra o dashboard, ative o **modo automático** e defina um limiar acima da umidade atual: a bomba liga, a umidade sobe e ela desliga ao atingir limiar + histerese.

## Rodar o firmware no Wokwi
1. Crie um projeto ESP32 em [wokwi.com](https://wokwi.com) e cole `firmware/src/main.ino`, `diagram.json` e `libraries.txt` (ou use a extensão Wokwi do VS Code).
2. O Wokwi roda na nuvem e **não enxerga `localhost`**: exponha o servidor com um túnel (ex.: `ngrok http 5000`) e ajuste `BASE_URL` e `API_KEY` no código.
3. Inicie a simulação. Gire o potenciômetro (umidade do solo) e acompanhe o painel.

## API
Rotas do painel exigem login (sessão); rotas do ESP32 exigem o cabeçalho `X-API-Key`.

| Método | Rota | Acesso | Função |
|---|---|---|---|
| POST | `/api/login`, `/api/logout` | — | Autenticação |
| POST | `/api/leituras` | dispositivo | Recebe leitura (JSON) e aplica a automação |
| GET | `/api/leituras?periodo=hoje\|7d\|30d` | usuário | Histórico (reduzido a ≤300 pontos) |
| GET | `/api/leituras/ultima` | usuário | Leitura mais recente |
| GET | `/api/estado` | usuário | Leitura, config, online, bomba e alertas (usado pelo painel) |
| POST | `/api/comandos` | usuário | Comando `{"estado":"ligar"\|"desligar"}`; 503 se o dispositivo estiver offline |
| GET | `/api/comandos/pendente` | dispositivo | Próximo comando + intervalo de leitura |
| GET/PUT | `/api/config` | usuário | Limiar, histerese, modo automático, intervalo e faixas |
| GET | `/api/acionamentos` | usuário | Histórico de acionamentos |
| GET/POST | `/api/usuarios`, `/api/dispositivos` | admin | Gestão (UC08) |

Exemplo de leitura:
```json
{"temperatura": 26.4, "umidade_ar": 63, "umidade_solo": 41.2, "luminosidade": 72, "rele": false}
```

## Testes
```bash
cd backend && pytest -q
```
Cobrem autenticação, validação, persistência, comando manual (online/offline), automação com histerese, alertas e perfis.

## Decisões e limitações
- **Evolução do modelo da Entrega 1:** `acionamentos.executado`, `dispositivos.api_key/ultimo_contato`, `leituras.rele` e novos campos em `configuracoes` (histerese, intervalo, faixas de alerta).
- Dispositivo "offline" = sem contato há mais de 30 s (`OFFLINE_APOS_S`).
- Um comando é marcado como executado ao ser entregue ao ESP32 (sem confirmação de retorno).
- Em modo automático, a automação pode sobrescrever um comando manual.
- O painel opera um dispositivo (múltiplas propriedades estão fora do escopo).
- Horários são salvos em UTC e exibidos no fuso do navegador. Para produção: HTTPS, cookie `Secure`, proteção CSRF e limite de tentativas de login.
