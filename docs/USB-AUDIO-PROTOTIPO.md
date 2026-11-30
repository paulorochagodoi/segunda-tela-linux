# Áudio estéreo no protótipo USB

O áudio é opcional no host e no receptor Android. O host oferece AAC-LC,
estéreo, 48 kHz, 128 kbit/s em uma conexão TCP própria na porta 5902.
O vídeo mantém a porta 5901. Cada conexão usa o código temporário de 8
dígitos da sessão. O canal de áudio também encerra o aceite após 8
tentativas inválidas.
O receptor só tenta conectar o áudio quando a opção de áudio está marcada.
O host só inicia captura de som depois dessa conexão autenticada.

No Linux com PipeWire, a saída padrão é consultada com `pactl get-default-sink`
e identificada no grafo `pw-dump Node` por sua classe `Audio/Sink` e número
serial. A captura usa `pipewiresrc` ligada ao monitor desse destino por
`stream.capture.sink=true`. As opções `node.dont-fallback`,
`node.dont-reconnect` e `node.dont-move` mantêm o destino vinculado.
A seleção é fixa durante a sessão. Uma saída ausente ou que não pode ser
identificada interrompe o canal de áudio. A escolha da saída padrão do
Linux pertence ao usuário e não é alterada pelo protótipo.

## Teste local

Estes comandos usam fontes sintéticas de vídeo e áudio, sem tocar na saída
ou no microfone do computador.

```sh
PYTHONPATH=src /usr/bin/python3 -m segunda_tela.usb.h264 --frames 600 --realtime
PYTHONPATH=src /usr/bin/python3 -m segunda_tela.usb.h264 --frames 600 --realtime --audio
```

A fila de AAC no appsink tem limite de seis unidades comprimidas, cerca de
128 ms. Sob atraso, ela descarta as mais antigas. Os timestamps deixam
explícito o salto no fluxo. O limite do envio TCP de áudio é 250 ms.
Falha ou ausência do canal de áudio permite continuar o vídeo.
O protocolo de vídeo e o comportamento original de apresentação são
preservados quando a opção do Android está desmarcada.

## Relógio e reprodução

O primeiro quadro de vídeo define a origem no relógio monotônico do Linux.
Os timestamps de vídeo e de AAC usam essa origem. O receptor cria uma origem
correspondente no relógio Android com 150 ms de reserva quando recebe o
primeiro quadro. O vídeo é agendado na Surface usando essa origem.
O AAC passa por MediaCodec e o PCM estéreo é reproduzido pelo AudioTrack.

O receptor consulta o timestamp do AudioTrack para estimar quando cada
bloco PCM será ouvido. Diferenças maiores que 12 ms geram inserção de silêncio
ou descarte limitado a 2.048 amostras por canal e bloco. A correção protege a
fila durante deriva e atraso. Alterações audíveis precisam ser avaliadas no
hardware. O log `SegundaTelaUsbAudio` registra os timestamps desejados e
estimados, amostras inseridas/removidas, disponibilidade do timestamp e
faltas de dados (`underruns`). Quando o timestamp do AudioTrack não está
disponível, a estimativa usa o relógio local. Esses casos devem aparecer na
análise como medição parcial.

## Ensaio físico posterior

A instalação deste APK com áudio e a captura do som do desktop precisam de
autorização aplicável para um novo ensaio. Use o procedimento de vídeo do
guia USB-H264-PROTOTIPO, acrescentando `--audio`, a opção correspondente no
app e um túnel temporário sem sobrescrita para a porta 5902.
Confirme no grafo PipeWire que a captura está ligada ao monitor da saída
escolhida. Registre seu serial e a ausência de ligação a fontes de microfone.
Ao final, remova os dois túneis e os recursos específicos do ensaio.

Produza no desktop um padrão audiovisual sintético com contador de quadros,
flashes e pulsos sonoros de timestamps conhecidos. Meça 180 s após o
aquecimento com movimento contínuo. Cruze a sequência/PTS de vídeo com
apresentações da camada SurfaceFlinger, usando a mesma análise do ensaio
de vídeo. Para o áudio, cruze o PTS dos blocos com os timestamps do
AudioTrack e derive o intervalo em que o pulso será reproduzido.
Compare esses instantes com os flashes correspondentes e reporte desvio A/V,
mediana, p95 e deriva entre o início e o fim dos 180 s.

Registre pelo menos 10.800 quadros distintos apresentados na janela de
180 s, taxas por segundo, perdas/repetições, pausas, desconexões,
underruns e a avaliação de interrupções perceptíveis. Se a medição Android
não permitir correlacionar os eventos ou a taxa ficar abaixo de 60/s,
o resultado permanece parcial.

[Formatos de mídia do Android](https://developer.android.com/media/platform/supported-formats) ·
[AudioTrack](https://developer.android.com/reference/android/media/AudioTrack) ·
[Propriedades PipeWire](https://docs.pipewire.org/page_man_pipewire-props_7.html)
