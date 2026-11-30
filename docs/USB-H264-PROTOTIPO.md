# Protótipo USB H.264 a 1920×1080

O host Linux captura a saída estendida com EVDI e usa GStreamer com
`vapostproc` e `vah264enc`. O receptor Android seleciona um decodificador
MediaCodec por hardware e renderiza direto numa Surface. A entrada do
protótipo é só no Linux. O modo USB-VNC e o Wi-Fi continuam com seus próprios
caminhos. O protótipo tem resolução fixa e encerra se o modo EVDI mudar.

Localmente, use Python com PyGObject e GStreamer com os plugins VA, H.264 e
appsink. Os dois comandos abaixo usam o padrão sintético de bola e um socket
Unix dentro do processo, sem criar saída de vídeo.

```sh
PYTHONPATH=src /usr/bin/python3 -m segunda_tela.usb.h264 --frames 600
PYTHONPATH=src /usr/bin/python3 -m segunda_tela.usb.h264 --frames 600 --realtime
```

O primeiro mede a vazão máxima da rota e o segundo mede a cadência com fonte
de 60 Hz. A validação local confere 600 unidades H.264 (AUs), sequência, timestamps
crescentes, perfil High nível 4.2 no SPS, PPS e marcador de fim. Uma AU
carrega um quadro codificado. O encoder não usa quadros B. A vazão informada
é a do vídeo produzido. A vazão física do cabo será medida no tablet.
A base USB contém a captura RGBx e o acesso aos quadros com dano,
necessários para reutilizar o EVDI sem mudanças no caminho compartilhado.

## Receptor Android

Com JDK 17, Android SDK 34 e Gradle 8.11.1 disponíveis, compile localmente.

```sh
gradle -p prototypes/usb-h264-android :app:assembleDebug :app:lintDebug
```

O APK de depuração sai em
`prototypes/usb-h264-android/app/build/outputs/apk/debug/app-debug.apk`.
O receptor requer Android 11 ou superior. Ele pede ao sistema uma camada de
60 Hz e testa o suporte anunciado pelo decoder a 1080p60 High 4.2.
A frequência real do painel e a capacidade do decoder precisam ser medidas.

## Validação no Galaxy Tab S10 FE

1. Com autorização para instalar e testar, desbloqueie o tablet, coloque-o na horizontal, instale o
   APK e confirme a conexão USB. Configure o túnel temporário com
   `adb reverse --no-rebind tcp:5901 tcp:5901` e inicie no Linux
   `PYTHONPATH=src /usr/bin/python3 -m segunda_tela.usb.h264 --source evdi --listen`.
   Digite o token temporário no app. O servidor escuta só em `127.0.0.1` e o
   app se conecta só ao loopback do tablet. A porta não é a do VNC.
2. Confirme no compositor que a saída EVDI está **estendida**, em
   1920×1080 a 60 Hz. Mantenha o bVNC fora da sessão e o receptor em primeiro
   plano. Abra `prototypes/usb-h264-android/frame-counter.html` em tela
   cheia na nova saída. O padrão se move em todos os quadros. O contador
   decimal e as 16 células binárias identificam as mudanças. Espaço alterna
   o quadrado de referência para medir latência.
3. Após o aquecimento, meça **180 s contínuos** com o contador em movimento.
   Cruze quadros capturados, enviados, recebidos, decodificados e renderizados
   pelos contadores do host e pela tag `SegundaTelaUsb` do Android. O log
   também registra lacunas, repetições, pausas acima de 100 ms, fechamento e
   latência da chegada ao receptor até a Surface. Compare a fase de captura
   EVDI com a de codificação e a vazão JPEG do modo legado separadamente.
   Se a captura limitar a taxa, repita com `--evdi-poll-fps 90` ou `120`.
   Essa opção muda só os pedidos desta instância do protótipo.
4. Confirme a apresentação física do contador com gravação externa contínua
   a 240 fps, sem interpolação, ou com instrumentação equivalente que prove
   apresentação e identifique cada quadro. Conte valores distintos na janela
   cronometrada de 180 s, valores saltados e repetições inesperadas. Um painel
   a 90 Hz pode manter o mesmo quadro por mais de uma atualização física.
   Para a meta de 60/s, exija pelo menos 10.800 quadros distintos e reporte
   também a cadência por segundo, as pausas e desconexões. O callback
   MediaCodec é útil para o diagnóstico, mas pode ser entregue em lote e
   não verifica os pixels do painel.
5. Para latência óptica, filme a tecla de teste e a mudança do quadrado no
   tablet no mesmo vídeo. Repita e reporte mediana/p95. No software, reporte
   também EVDI entregue → AU, tempo do envio e chegada → Surface. Esses
   intervalos usam relógios locais. Não os some como latência óptica.
6. Ao encerrar, feche o receptor e o host, remova o túnel de teste com
   `adb reverse --remove tcp:5901` e confirme que o EVDI foi desconectado.

[GStreamer vah264enc](https://gstreamer.freedesktop.org/documentation/va/vah264enc.html) ·
[Android MediaCodec.OnFrameRenderedListener](https://developer.android.com/reference/android/media/MediaCodec.OnFrameRenderedListener)
