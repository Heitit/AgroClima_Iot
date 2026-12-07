# AgroClima_Iot
Mede temperatura e umidade do ar (DHT22), umidade do solo e luminosidade (LDR) com um **ESP32 (simulado no Wokwi)**, envia os dados por **HTTP REST/JSON** a uma **API Flask** com banco **PostgreSQL**, e exibe tudo em um **dashboard web** responsivo que também liga/desliga a bomba (manual ou automático por limiar de umidade do solo).
