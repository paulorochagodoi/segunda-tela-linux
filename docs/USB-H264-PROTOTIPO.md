# USB H.264 com modo selecionável


O padrão é 1920×1200@60, só imagem. A seleção do launcher acontece antes da
sessão e persiste em `~/.config/segunda-tela/usb.conf` (ou XDG_CONFIG_HOME).
`--choose-mode` força a lista novamente. Não há troca de resolução ao vivo.
O APK com modos deve acompanhar o host; o APK do release 1200p antigo rejeita
outros HELLOs. Preferência é somente dado, nunca shell executado.

| Modo CLI | AVC High | Aspecto | Escala padrão | Estado |
|---|---|---|---|---|
| 1920x1200@60 | 5.0 | 16:10 | 100% | Padrão; host VA novo aguarda ensaio real |
| 1920x1080@60 | 4.2 | 16:9 | 100% | Ensaio no aparelho pendente |
| 2560x1600@60 | 5.1 | 16:10 | 150% | Experimental; fluidez inferior no Tab S10 FE+ |
| 2880x1800@60 | 5.2 | 16:10 | 150% | Tab S10 FE+ nativo; experimental, ensaio pendente |
| 1280x800@60 | 4.1 | 16:10 | 100% | Modo leve; ensaio pendente |
| 2160x1856@60 | 5.1 | 135:116 | 200% | Fold 6; experimental |
| 1080x928@60 | 4.1 | 135:116 | 100% | Fold 6 leve; experimental |

Os sete EDIDs CVT-RB anunciam apenas o modo escolhido. Checksum/DTD foram
validados em memória, inclusive 135:116; aplicar esses modos e escala HiDPI no
COSMIC/EVDI real ainda requer ensaio autorizado. A escala é escolhida no seletor e aplicada pelo host só no EVDI.
O host otimizado mantém NV12 em superfícies VAMemory entre VPP/encoder.
**Essa alteração também afeta 1920×1200; exige ensaio real antes de substituir
o host diário.** Apenas o driver VA AMD local foi exercitado. Não altere
host/atalho/APK em uso durante desenvolvimento.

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
crescentes, perfil High e nível exato do modo no SPS, PPS e marcador de fim. O padrão
usa 5.0; os dois modos leves negociam 4.0/4.1 no VA e declaram 4.1 no socket,
sem reduzir níveis nem alterar perfil/dimensões/sintaxe. Uma AU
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
a taxa anunciada no HELLO e testa formato/nível e
`areSizeAndRateSupported(W,H,FPS)` no decoder por hardware.
A frequência real do painel e a capacidade do decoder precisam ser medidas.

## Visualização no tablet

Após receber vídeo, o receptor entra em tela cheia, oculta o formulário,
as estatísticas e as barras do sistema. Toque no vídeo ou use Voltar para
mostrar os controles. O botão **Tela cheia** permite retornar à visualização.
Um gesto na borda revela temporariamente as barras do Android.

O encaixe usa W/H do HELLO: preenche quando a proporção bate e usa barras,
sem crop, quando difere. No padrão 1920×1200, o Tab S10 FE+ landscape mantém
16:10. Nos modos Fold a proporção é 135:116. Rotação/mudanças de tamanho
remeasurem o vídeo; se Android destruir a superfície, encerra de forma
controlada e pede reconexão. Dobra/decoder do Fold ainda não foram ensaiados.
O toque só alterna controles; não envia coordenadas ao Linux. Mouse do Linux
é roteado pelo compositor. O fundo dos controles permanece preto.

## Resultado sintético e limite de interpretação

No pipeline serial antigo, os modos 2560×1600/2160×1856 produziram 33–34 AUs/s.
O baseline 1200p produziu 59,99/s. Com NV12 em VA e geração da bola desacoplada
por fila de 2 buffers, ambos os modos grandes produziram 59,97/s em 1800 quadros;
o Revisor também observou aproximadamente 60/s independentemente. Isso
comprova viabilidade da rota local de processamento para esses padrões,
sem fixar teto de 33/s na rota real, nem provar 60 fps no tablet.
A fila extra é somente do sintético: EVDI já tem feeder/appsrc limitados.
CPU pertence ao processo; GPU amostrada é global/compartilhada. Bitrate alvo
permanece 14Mbit/s em todos os modos. Outros drivers, captura real, guard de
layout, cabo e apresentação Android continuam sem validação nesta mudança.

## Validação no Galaxy Tab S10 FE+ (somente com autorização)

1. Com autorização para instalar e testar, desbloqueie o tablet, coloque-o
   na horizontal, instale o APK e confirme a conexão USB. Configure o túnel temporário com
   `adb reverse --no-rebind tcp:5901 tcp:5901` e inicie no Linux
   `PYTHONPATH=src /usr/bin/python3 -m segunda_tela.usb.h264 --source evdi --listen --mode 1920x1200@60`.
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

## Modo nativo do Galaxy Tab S10 FE+ (SM-X626B)

O painel é 2880×1800 (Android `wm size` em orientação natural: 1800×2880,
320 dpi). O modo 2880×1800@60 continua experimental e não é instalado
automaticamente; requer APK e host que conheçam esse HELLO.

H.264 usa macroblocos com arredondamento para cima: 180×113 = 20.340 por
quadro, 1.220.400 por segundo a 60 Hz. O limite MaxMBPS do nível 5.1 é
983.040; o nível 5.2 permite 2.073.600 e MaxFS 36.864. Portanto o modo
exige High 5.2, não 5.1. Referências: [ITU-T H.264, tabela A-1](https://www.itu.int/rec/T-REC-H.264-202606-I/en),
[tabela publicada pelo FFmpeg](https://www.ffmpeg.org/doxygen/4.1/h264__levels_8c_source.html).

O `vah264enc` AMD local negociou High 5.2 e entregou 30 AUs com SPS
validado ao receptor por socket local. Isso confirma negociação, sem medir
fps sustentado. O XML do decoder `c2.exynos.h264.decoder` do SM-X626B
anuncia até 4096×2176, 34.816 blocos e 1.944.000 blocos/s, suficientes
para esse tamanho/taxa. A confirmação pela API MediaCodec e a reprodução
real deste modo ainda dependem de autorização para instalar e ensaiar o
novo APK; o app mantém `isFormatSupported` e `areSizeAndRateSupported`.

No ensaio 2560×1600, o COSMIC reaplicou escala 150% à saída EVDI,
reduzindo a área lógica para aproximadamente 1707×1067. O Surface Android
media 2880×1800 e preservava 16:10; ampliação do conteúdo deve ser
investigada primeiro na escala do compositor. O seletor agora permite escolher a escala por modo, sem alterar a saída eDP. O ensaio inicial descrito acima usou a escala restaurada pelo compositor.

O host aplica a escala escolhida somente na saída EVDI da sessão e valida o valor antes de capturar. Preserva posição e escala do painel interno. A CLI `--scale 1|1.25|1.5|2` substitui o padrão por modo.

Ensaio Fold 6 em 2160×1856/100%: Paulo relatou lentidão e desconexão após dobrar/desdobrar. O padrão agora é 200% para legibilidade. Os relato posterior confirmou que voltou à tela inicial sem aviso; recuperação da dobra permanece não validada. Escala altera tamanho lógico do conteúdo, não a quantidade de pixels codificados nem garante fluidez.

APK 0.4 (4) trata mudança de densidade junto de orientação/tamanho. Se o Android ainda recriar a Activity, restaura um aviso pedindo reconexão. Salva somente um booleano, sem código de pareamento nem reconexão automática. Não promete manter o stream vivo durante a dobra; o novo comportamento ainda requer ensaio no Fold. Referência: [mudanças de configuração Android](https://developer.android.com/guide/topics/resources/runtime-changes).
