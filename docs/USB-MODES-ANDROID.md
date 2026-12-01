# Etapa A: receptor USB com modo anunciado no HELLO

O host atual continua enviando 1920×1200@60; esta etapa não oferece escolha
no host ou launcher. O receptor mantém STH1 e valida a lista fechada:

| Modo | Nível AVC High |
|---|---|
| 1920×1200@60 (padrão) | 5.0 |
| 1920×1080@60 | 4.2 |
| 2560×1600@60 | 5.1 |
| 1280×800@60 | 4.1 |
| 2160×1856@60 (135:116) | 5.1 |
| 1080×928@60 (135:116) | 4.1 |

Mesmo na lista, o modo só é aceito se um decoder AVC por hardware anunciar
suporte ao formato/nível e `areSizeAndRateSupported(W,H,FPS)`. Um modo fora
da lista ou sem decoder recebe mensagem explícita; o socket/threads/decoder
são encerrados pelo caminho normal de cleanup. Não se escolhe modo no tablet.

O encaixe usa W/H recebidos: preenche quando a proporção coincide e mantém
barras sem crop nas demais proporções. Toque só alterna controles locais;
não há envio de coordenadas de toque/mouse ao Linux neste receptor. O mouse
do Linux permanece sob o compositor.

Rotação e mudanças de tamanho/configuração (incluindo dobrar/desdobrar)
recalculam o encaixe sem recriar a Activity quando a superfície permanece.
Se o Android destruir a superfície, o receptor encerra de forma controlada
e pede reconexão; o modo enviado pelo host não muda. O comportamento real do
Fold 6, a capacidade de seu decoder e as transições de superfície ainda
precisam de ensaio autorizado. Não foram instalados APKs nem alteradas telas.

Verificação local, com JDK já disponível:

```sh
JAVA_HOME=/caminho/do/jdk17 ./scripts/test-usb-android.sh
gradle --offline --no-daemon -p prototypes/usb-h264-android :app:assembleDebug :app:lintDebug
```

Os testes JVM cobrem HELLO, rejeições, tabela e encaixe; não simulam
MediaCodec real, ciclo de vida Android ou apresentação de quadros no painel.
