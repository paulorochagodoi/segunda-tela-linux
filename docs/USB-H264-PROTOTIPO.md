# Protótipo USB H.264 a 1920×1200

O host Linux captura a saída estendida com EVDI e usa GStreamer com
`vapostproc` e `vah264enc`. O receptor Android seleciona um decodificador
MediaCodec por hardware e renderiza direto numa Surface. A entrada do
protótipo é só no Linux. O modo USB-VNC e o Wi-Fi continuam com seus próprios
caminhos. O host vincula a saída EVDI ao conector DRM e verifica, no COSMIC,
se ela está estendida antes de habilitar a captura. Cada quadro fica
vinculado ao serial de layout validado. Duas sincronizações Wayland após a
captura aguardam os eventos do compositor, inclusive quando o COSMIC
anuncia a mudança após o primeiro callback de sincronização. Qualquer mudança de serial invalida a sessão inteira, inclusive se o
layout já voltou a estender. Ao perder a confirmação, o host descarta as
filas e exige uma nova sessão. O protótipo depende do gerenciador de saídas
Wayland do COSMIC e da identificação DRM do EVDI.

Localmente, use Python com PyGObject e GStreamer com os plugins VA, H.264 e
appsink. Os dois comandos abaixo usam o padrão sintético de bola e um socket
Unix dentro do processo, sem criar saída de vídeo.

```sh
PYTHONPATH=src /usr/bin/python3 -m segunda_tela.usb.h264 --frames 600
PYTHONPATH=src /usr/bin/python3 -m segunda_tela.usb.h264 --frames 600 --realtime
```

O primeiro mede a vazão máxima da rota e o segundo mede a cadência com fonte
de 60 Hz. A validação local confere 600 unidades H.264 (AUs), sequência, timestamps
crescentes, perfil High nível 5.0 no SPS, PPS e marcador de fim. Uma AU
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
60 Hz e testa o suporte anunciado pelo decoder a 1920×1200p60 High 5.0.
A frequência real do painel e a capacidade do decoder precisam ser medidas.

## Visualização no tablet

Após receber vídeo, o receptor entra em tela cheia, oculta o formulário,
as estatísticas e as barras do sistema. Toque no vídeo ou use Voltar para
mostrar os controles. O botão **Tela cheia** permite retornar à visualização.
Um gesto na borda revela temporariamente as barras do Android.

A imagem usa 1920×1200 (16:10), o mesmo aspecto do eDP do notebook e do
Tab S10 FE em landscape (2880×1800). O SurfaceView preenche a tela sem
letterbox quando o aspecto bate; se sobrar faixa, encaixa sem cortar.
O receptor também usa fundo preto ao mostrar os controles.

## Validação no Galaxy Tab S10 FE

1. Com autorização para instalar e testar, desbloqueie o tablet, coloque-o
   na horizontal, instale o APK e confirme a conexão USB. Configure o túnel temporário com
   `adb reverse --no-rebind tcp:5901 tcp:5901` e inicie no Linux
   `PYTHONPATH=src /usr/bin/python3 -m segunda_tela.usb.h264 --source evdi --listen`.
   Digite o código temporário de 8 dígitos no app. O servidor escuta só em
   `127.0.0.1` e o app se conecta só ao loopback do tablet. A porta não é a do
   VNC. O Linux aceita até 8 tentativas inválidas por sessão antes de encerrar
   o pareamento; após a conexão legítima, o aceite fecha.
2. Confirme no compositor que a saída EVDI está **estendida**, em
   1920×1200 a 60 Hz. Mantenha o bVNC fora da sessão e o receptor em primeiro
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
4. Confirme a apresentação na camada de vídeo do SurfaceFlinger por
   180 s. No Perfetto, confirme se a fonte `android.surfaceflinger.frame`
   entrega eventos `PRESENT_FENCE` da camada do protótipo com números de
   quadro e timestamps. Se indisponível, use `dumpsys SurfaceFlinger --latency`
   com o nome exato da camada e colete amostras a intervalos menores que o
   histórico retornado. Deduplique os registros e descarte timestamps
   inválidos ou pendentes. Cruze a sequência e os timestamps com o log
   `SegundaTelaUsbFrame`. Um painel de 90 Hz pode manter o mesmo quadro por
   mais de uma atualização. Exija pelo menos 10.800 quadros distintos
   efetivamente apresentados. Registre taxa por segundo, perdas, repetições,
   pausas e desconexões. Se os dados do Android forem insuficientes para
   distinguir a apresentação, indique que a medida é parcial. A gravação
   óptica do contador no tablet a 240 fps, sem interpolação, fica como
   alternativa para um ensaio autorizado separadamente.
5. Reporte EVDI entregue → AU, verificação do layout, tempo de envio e
   chegada → Surface separadamente. O cruzamento com o SurfaceFlinger usa os
   timestamps da apresentação no Android. Os relógios do Linux e do
   Android são independentes. Esses intervalos não medem a latência óptica.
6. Ao encerrar, feche o receptor e o host, remova o túnel de teste com
   `adb reverse --remove tcp:5901` e confirme que o EVDI foi desconectado.

[GStreamer vah264enc](https://gstreamer.freedesktop.org/documentation/va/vah264enc.html) ·
[Android MediaCodec.OnFrameRenderedListener](https://developer.android.com/reference/android/media/MediaCodec.OnFrameRenderedListener)


O COSMIC agenda a notificação de layout no ciclo do compositor e publica
um novo serial a todos os clientes do gerenciador de saídas.
[Aplicação do layout](https://github.com/pop-os/cosmic-comp/blob/0681eaf/src/wayland/handlers/output_configuration.rs#L227-L231) ·
[Notificação do serial](https://github.com/pop-os/cosmic-comp/blob/0681eaf/src/wayland/protocols/output_configuration/mod.rs#L276-L320)
