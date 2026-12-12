# Multimapa próprio — Polo, Toro e BMW F30

Cada pasta tem:
* o `.bin` com o multimapa habilitado;
* o `.csv` para importar no WinOLS;
* um `LEIA-ME.md` com o jeito de trocar de posição e os avisos.

As cópias são idênticas à fábrica: é nelas que você edita os mapas, à mão.

| Carro | Mapa de fábrica | Cópias para editar | Como troca | Aviso no painel | Liga em |
|---|---|---|---|---|---|
| Polo 1.0 TSI | `POSICAO 4 (fabrica)` | `POSICAO 1` a `3` | pé no freio + botão do piloto automático (um avança, outro volta) | conta-giros mostra posição × 2000 rpm | fábrica |
| Toro (EDC17C69) | `Mapa 1 (ATUAL)` | `Mapa 2` a `4` | pé no freio + botão do piloto automático, com o carro parado | conta-giros mostra nº do mapa × 2000 rpm por ~1,5 s | fábrica |
| BMW 320i F30 | `POSICAO 4 (fabrica)` | `POSICAO 1` a `3` | carro parado, pé fora do acelerador: 3/4/5/6 trocas no botão de modo de condução (alternando cima/baixo) + 2 s de pausa = P1/P2/P3/P4. Reserva: motor desligado, 3/4/5/6 pisadas no acelerador até o fundo | nenhum | fábrica |

Antes de gravar, em todos os carros:
* Nada foi testado em carro nem em bancada, só em emulação. Teste primeiro na **bancada**, com um jeito de regravar.
* **Corrija o checksum** no WinOLS ou na ferramenta de gravação.
* Ao editar as posições, ajuste junto o **torque monitoring** e os limitadores.
