# AgroClima IoT — Relatório Técnico Final

**Autor:** Heitor Antonio Marques Júnior · Tecnologia em Análise e Desenvolvimento de Sistemas · UNIFACCAMP
**Disciplina:** Tema Integrador IV — Internet das Coisas
**Repositório:** [PREENCHER: link do GitHub] · **Vídeo:** [PREENCHER: link]

## 1. Introdução
Pequenos produtores rurais e estufas comunitárias costumam irrigar por estimativa visual ou horário fixo, o que causa desperdício de água, estresse hídrico e maior risco de pragas. O AgroClima IoT mede variáveis do microclima, armazena o histórico, exibe os dados em um painel web e permite acionar a irrigação remotamente ou de forma automática, a partir de um limiar de umidade do solo. Este relatório consolida as quatro entregas da disciplina (concepção, protótipo de borda, sistema web e demonstração).

**Objetivos:** coletar temperatura, umidade do ar, umidade do solo e luminosidade; armazenar o histórico; exibir valores e gráficos; permitir acionamento remoto; automatizar a irrigação por limiar.

## 2. Requisitos e modelagem (Entrega 1)
Foram especificados 11 requisitos funcionais (RF01–RF11), 6 não funcionais (RNF01–RNF06) e 11 casos de uso com três atores (produtor rural, administrador e ESP32). Os documentos completos estão na Entrega 1; esta seção resume o que orientou a implementação: comunicação HTTP REST/JSON (RNF01), atualização do painel em até 10 s (RNF02), interface responsiva (RNF03), senhas com hash e comandos só de usuários autenticados (RNF04).

## 3. Arquitetura
Três camadas: **borda** (ESP32 com DHT22, sensor de solo, LDR e relé), **servidor** (API Flask + PostgreSQL) e **cliente** (dashboard em HTML/CSS/JS com Chart.js).

- Leituras: ESP32 → `POST /api/leituras` → validação → banco → painel.
- Comandos: painel → `POST /api/comandos` → fila no banco → ESP32 consulta `GET /api/comandos/pendente` a cada 3 s → relé.
- Escolha do *polling* em vez de MQTT: mantém o RNF01 (HTTP REST), dispensa um broker e é simples de depurar; a contrapartida é latência de até 3 s para comandos.

**Modelo de dados:** `usuarios`, `dispositivos`, `leituras`, `configuracoes`, `acionamentos`. Em relação à Entrega 1 foram acrescentados `dispositivos.api_key` e `ultimo_contato`, `leituras.rele`, `acionamentos.executado` e, em `configuracoes`, histerese, intervalo de leitura e faixas de alerta — necessários para autenticar o dispositivo, detectar "offline", confirmar entrega de comandos e cumprir RF01/RF11.

## 4. Implementação
**Firmware (Entrega 2).** C++/Arduino no ESP32, simulado no Wokwi. A cada intervalo (padrão 10 s, configurável pelo servidor) lê os sensores e envia JSON; a cada 3 s consulta comando pendente e aciona o relé. O solo é simulado por potenciômetro; com sensor real capacitivo é preciso calibrar/inverter a escala. Como o Wokwi roda na nuvem, o servidor local é exposto por túnel.

**Backend.** Flask + SQLAlchemy. Rotas do dispositivo usam chave `X-API-Key`; rotas do painel usam sessão com senha em hash (Werkzeug). Entradas são validadas por faixa (ex.: umidade 0–100 %).

**Automação (RF08).** Com o modo automático ativo, uma leitura abaixo do limiar gera comando *ligar*; ao atingir limiar + histerese (padrão 15 pontos percentuais) gera *desligar*. A histerese evita liga/desliga repetido perto do limiar. Cada acionamento é registrado com origem manual ou automática.

**Dashboard (Entrega 3).** Valores atuais, indicador online/offline, alertas de variáveis fora da faixa (RF11), gráficos de 24 h/7 d/30 d (≤300 pontos por gráfico, com média por blocos), botões de irrigação, modo automático, limiar e histórico de acionamentos. Atualiza a cada 5 s (RNF02).

**Fluxo alternativo do UC04.** Se o dispositivo não faz contato há mais de 30 s, o comando manual é recusado (HTTP 503) e nada é registrado como executado.

## 5. Testes e resultados
Foram escritos 8 testes automatizados (pytest) cobrindo autenticação por sessão e chave, validação de entradas, persistência de leituras, comando manual online/offline, automação com histerese, alertas e controle de perfis. Também foi feito um teste de ponta a ponta com o simulador `tools/simulador.py`: com o modo automático ativo e limiar de 58 %, a bomba foi acionada automaticamente ao cair abaixo do limiar, o comando foi entregue ao dispositivo e o acionamento apareceu no histórico com origem "automatica".

[PREENCHER: resultados do teste no Wokwi — prints do circuito, do Serial Monitor e do painel com dados reais da simulação, tempo medido entre clique e acionamento do relé.]

| Requisito | Situação | Evidência |
|---|---|---|
| RF01–RF03 | Atendido | Firmware, `POST /api/leituras`, tabela `leituras` |
| RF04–RF05 | Atendido | Cartões e gráficos do painel |
| RF06–RF09 | Atendido | Botões, limiar, automação, tabela `acionamentos` |
| RF10 | Atendido | Login por sessão |
| RF11 | Atendido | Alertas no painel |
| RNF01 | Atendido | HTTP REST + JSON |
| RNF02 | Atendido | Atualização a cada 5 s |
| RNF03 | Atendido por construção (CSS responsivo); [PREENCHER: print em celular] |
| RNF04 | Atendido | Hash de senha; comandos exigem sessão |
| RNF05 | [PREENCHER: após publicar no GitHub] | README |
| RNF06 | Atendido na especificação | ESP32, DHT22, LDR, relé |

## 6. Limitações e trabalhos futuros
Um único dispositivo; comando marcado como executado na entrega (sem confirmação do ESP32); a automação pode sobrescrever comandos manuais; ausência de HTTPS obrigatório, proteção CSRF e limite de tentativas de login; sem previsão do tempo, aplicativo nativo ou múltiplas propriedades (fora do escopo). Evoluções naturais: MQTT para menor latência, confirmação de execução pelo ESP32, notificações por e-mail/webhook e testes com sensores físicos.

## 7. Conclusão
O sistema cumpre o fluxo completo: coleta, transmissão, persistência, visualização e atuação remota ou automática. A principal lição foi separar bem as responsabilidades entre borda, API e painel, e tratar casos de falha (dispositivo offline, dados inválidos) desde o início.

## Referências
Documentação do Flask, SQLAlchemy, PostgreSQL, Chart.js, Wokwi e ESP32 (Arduino core).
