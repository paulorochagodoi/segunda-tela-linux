# Etapa B: modo USB no host/CLI

O host recebe `--mode WxH@FPS`, com lista fechada (sem interpolação de texto
arbitrário em GStreamer). O padrão continua `1920x1200@60`.

| Modo | AVC High | Aspecto |
|---|---|---|
| 1920x1200@60 | 5.0 | 16:10 |
| 1920x1080@60 | 4.2 | 16:9 |
| 2560x1600@60 | 5.1 | 16:10 |
| 1280x800@60 | 4.1 | 16:10 |
| 2160x1856@60 | 5.1 | 135:116 |
| 1080x928@60 | 4.1 | 135:116 |

`VideoMode` acompanha HELLO, caps, nível do encoder, tamanho RGBx, duração do
buffer, modo pedido ao COSMIC e checagem do modo observado (±1 Hz, incluindo
59/59,95 reportados para 60 Hz). EVDI recebe **somente o modo escolhido** no
EDID. Não altera os padrões dos caminhos VNC/Miracast.

Antes de enviar a primeira AU, o host exige SPS High com level_idc exato do
modo e PPS; também rejeita SPS incompatível anunciado depois. Para os dois
modos leves, VA pode escolher High 4.0 (subconjunto mais restrito de 4.1).
Nesse caso específico, o host eleva apenas a declaração level_idc 40→41
antes de enviar, sem mudar perfil, dimensões ou sintaxe; nunca reduz um nível.
A negociação do encoder aceita 4.0/4.1 nesses modos, e o socket exige 4.1 exato.
A tabela e a escolha de nível mínimo constam no
[fonte primário GStreamer VA 1.24.2](https://github.com/GStreamer/gstreamer/blob/1.24.2/subprojects/gst-plugins-bad/sys/va/gstvah264enc.c#L293).
 O receptor do
socket local verifica novamente HELLO e SPS/PPS. O APK da etapa A precisa ser
usado para modos diferentes de 1200p: o APK antigo rejeita esses HELLOs.

Exemplo de teste sintético local, sem saída EVDI, TCP, tablet ou janela:

```sh
PYTHONPATH=src /usr/bin/python3 -m segunda_tela.usb.h264 --mode 1080x928@60 --frames 60
/usr/bin/python3 scripts/measure-usb-synthetic.py --mode 2560x1600@60 --seconds 30 --output /caminho/absoluto/medicao
```

No medidor, `--seconds` define o número nominal de quadros (segundos ×60),
não uma promessa de duração real: uma rota abaixo de 60/s demora mais para
entregá-los. Há prazo máximo; o processo sintético próprio é encerrado se o
exceder, com estado de timeout no JSON. Janelas de 5 s e duração efetiva ficam
no log/JSON. CPU é do processo filho (100% = um núcleo); GPU é leitura global
do dispositivo via sysfs, quando disponível, e inclui outras cargas. Não
atribuir esse percentual somente ao encoder, nem inferir a carga do bloco de
vídeo a partir da ocupação global.

A fonte sintética inclui geração RGBx/conversão/encode/transporte socketpair.
A medição não isola o encoder e não mede captura EVDI, cabo USB, latência no
Android ou quadros apresentados. 60 Hz configurados não garantem 60 fps.

Para uso EVDI, a opção também acompanha `--source evdi --listen`, mas criar ou
trocar a saída exige sessão anterior encerrada e coordenação com o usuário.
Seleção no launcher/preferência é a etapa C; não há troca de modo ao vivo.
CVT-RB dos modos Fold foi verificado em memória (EDID/checksum/DTD), mas ainda
não foi aplicado em COSMIC/EVDI real. Escala HiDPI e capacidade dos aparelhos
precisam de ensaio autorizado.
