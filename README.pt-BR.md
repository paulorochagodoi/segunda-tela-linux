# Segunda Tela USB para Linux

[English](README.md)

Use um tablet Android como **monitor estendido do Linux por cabo USB**.
O caminho de uso atual captura um monitor virtual EVDI, codifica H.264 com
GStreamer VA e mostra a imagem no app Android deste projeto. Escolha a resolução antes de conectar; o padrão é
**1920×1200 a 60 Hz configurados**, horizontal 16:10, **só imagem**. Mouse e
teclado continuam no Linux.

Paulo relatou uso prolongado bem-sucedido no **Galaxy Tab S10 FE+**, preenchendo
a tela sem barras. Essa validação de uso **não mede nem garante 60 quadros
distintos apresentados por segundo**. O projeto ainda depende de hardware e
integrações específicas.

Esta branch prepara a seleção de resolução. O release publicado
`v0.4.0-usb-preview.1` usa 1200p fixo. O host novo também altera o tratamento
de memória VA em **todos os modos, incluindo 1200p**: precisa de ensaio real
autorizado antes de substituir a instalação diária. Só o driver VA AMD local
foi exercitado; outros drivers e o Fold 6 ainda não foram provados.

## Compatibilidade e pré-requisitos

- Linux **x86_64**, sessão **COSMIC Wayland**, `cosmic-randr`. O host verifica
  se o EVDI está estendido usando o gerenciador de saídas do COSMIC. Outros
  desktops, X11, Linux ARM e outros modelos Android não foram validados.
- Python **3.10+** em `/usr/bin/python3`, PyGObject (`gi`) do sistema e GStreamer
  1.x com `appsrc`, `appsink`, `vapostproc`, `vah264enc`, `h264parse`. GPU/driver
  VA capazes de codificar **H.264 High no modo/nível escolhido** (padrão 5.0, 1920×1200p60). Não há fallback para
  encoder por software nesse caminho.
- Módulo EVDI compatível com o kernel, **libevdi correspondente**, dispositivo
  DRM EVDI disponível e permissão do usuário para abri-lo. Secure Boot pode
  exigir cadastrar a chave de assinatura do DKMS antes de carregar o módulo.
- `adb`, `zenity`, cabo de dados, depuração USB habilitada e computador
  autorizado no tablet. Use um único dispositivo autorizado ou defina
  `ANDROID_SERIAL` com o serial do tablet antes de iniciar.
- Android **11 / API 30+**, decoder MediaCodec por hardware compatível com o
  formato e app `br.segundatela.usb` instalado.

O `.tar.gz` Linux contém fontes Python e scripts de instalação/inicialização.
Não é executável autossuficiente, AppImage nem `.deb`; não inclui nem instala
drivers, Python, GStreamer, VA, ADB ou Zenity. Os fontes não dependem da
arquitetura, mas o candidato destina-se ao ambiente x86_64 validado.
`scripts/build-deb.sh` continua sendo o empacotador do CLI legado, sem o
launcher USB de uso diário.

No Pop!_OS/Ubuntu, os nomes usuais incluem `python3-gi`,
`gir1.2-gstreamer-1.0`, `gstreamer1.0-tools`, `gstreamer1.0-plugins-base`,
`gstreamer1.0-plugins-bad` (VA e parser H.264), `gstreamer1.0-plugins-good`,
`adb`, `zenity`, `evdi-dkms` e `libevdi1`. Disponibilidade e driver VA variam
por distribuição; `cosmic-randr` vem do COSMIC. Leia
[scripts/setup-evdi.sh](scripts/setup-evdi.sh) e [COSMIC](docs/COSMIC.md) antes
de usar o setup opcional: ele usa root, altera configuração do kernel e pode
baixar/compilar EVDI upstream se os pacotes falharem. **Não execute setup nem
troque drivers com uma sessão ativa.**

## Instalar o aplicativo Linux

Quando publicados, baixe o `.tar.gz` Linux, APK Android e `SHA256SUMS` na
[página de releases](https://github.com/paulorochagodoi/segunda-tela-linux/releases).
Antes da publicação, compile o candidato conforme a seção de build.
No diretório com os arquivos baixados:

```sh
sha256sum -c SHA256SUMS
mkdir segunda-tela-extracted
tar -xzf segunda-tela-usb-linux-*.tar.gz -C segunda-tela-extracted
cd segunda-tela-extracted/segunda-tela-usb-linux-*
/usr/bin/python3 packaging/usb/install.py
```

Execute como usuário comum, **sem sudo**. O instalador copia o pacote para
`$XDG_DATA_HOME/segunda-tela-usb/<commit>` (padrão `~/.local/share`), cria
`~/.local/bin/segunda-tela-usb` e registra **Segunda Tela USB** no menu de
aplicativos. Não inicia app, não instala dependências, não altera tela e não
conecta tablet. `SOURCE_COMMIT` registra o SHA completo de origem. Você pode
mover/apagar a extração baixada depois; mantenha o diretório instalado.

Se quiser um ícone na área de trabalho, copie `segunda-tela-usb.desktop` de
`$XDG_DATA_HOME/applications` (padrão `~/.local/share/applications`) para a
pasta da área de trabalho e marque como confiável/executável se o desktop
exigir. O atalho do menu não precisa dessa cópia.

O instalador recusa sobrescrever atalhos ou uma revisão existente. Para
atualizar, encerre a sessão de propósito, guarde/mova o antigo
`~/.local/bin/segunda-tela-usb` e o `.desktop` do menu e execute o novo
instalador. Mantenha a revisão anterior para voltar atrás. Isso também
protege atalhos personalizados dos primeiros usuários. Não há atualizador
automático nem script de desinstalação.

## Instalar o app Android

Abra o APK baixado no instalador do Android e autorize a origem se solicitado.
Ou, depois de autorizar a depuração USB:

```sh
adb install -r segunda-tela-usb-android-debug.apk
```

Este candidato é um **APK assinado para depuração**, versionName `0.4`,
versionCode `4`, pacote `br.segundatela.usb`, sem bibliotecas nativas de ABI
específica. Ainda não há assinatura/canal de atualização de produção. Se a
assinatura diferir do app instalado, mantenha a instalação até planejar sua
remoção: desinstalar apaga os dados. Não instale/atualize durante o uso como
monitor.

## Conectar e encerrar

1. Conecte o cabo de dados, desbloqueie o tablet e aceite a depuração USB.
   Tenha os pré-requisitos Linux e o APK instalados.
2. Abra **Segunda Tela USB** no menu Linux ou execute
   `~/.local/bin/segunda-tela-usb` num terminal da sessão COSMIC.
3. Escolha o modo na lista de resoluções, com o último salvo pré-selecionado.
   **Usar este modo** salva a seleção e mostra a lista de novo na próxima vez.
   **Sempre <modo salvo> (salvo), sem perguntar** repete o modo salvo que o
   botão mostra (não a linha recém-destacada) e pula a lista nas próximas
   aberturas.
   Cancelar não inicia host nem operação ADB. O launcher então cria o túnel ADB reverso **5901**, abre o app Android e mostra
   um **código novo de 8 dígitos no Linux**. Digite-o no tablet, deixe
   **áudio desmarcado** e toque **Conectar**.
4. Após autenticar, o host cria a saída EVDI e pede ao COSMIC o modo escolhido,
   estendida à direita do painel eDP interno. Mova janelas para ela com
   mouse/teclado do Linux. Mantenha o tablet na horizontal.
5. Ao receber vídeo, o app entra em tela cheia. Toque na imagem ou use
   Voltar para mostrar os controles; **Tela cheia** esconde-os novamente.
   Gestos na borda mostram temporariamente as barras do Android. A imagem
   encaixa sem recorte.
6. Feche a janela do código / **Encerrar sessão** no Linux ou toque
   **Encerrar** no tablet. O launcher encerra somente seu próprio host e
   remove somente o túnel que criou. EVDI desconecta com o host. Abra o
   atalho de novo para obter nova sessão/código.

Uma segunda abertura recusa assumir outro launcher ou uma porta ocupada;
não reconecta nem derruba host existente. Se um túnel ADB órfão bloquear o
início, encerre primeiro a sessão anterior; só quando nenhuma sessão o usar,
rode `adb reverse --remove tcp:5901` e abra novamente. No terminal, erros e
diagnósticos vão para stderr; o launcher não grava o código em logs.
A janela recebe o código por um pipe privado em stdin, sem colocá-lo nos
argumentos do Zenity. Não compartilhe códigos nem os inclua em relatórios.

## Resolução e preferência

| Modo | AVC High | Aspecto | Escala padrão | Validação/estado |
|---|---|---| --- |---|
| 1920×1200@60 | 5.0 | 16:10 | 100% | Padrão; uso anterior validado, host VA novo aguarda ensaio real |
| 1920×1080@60 | 4.2 | 16:9 | 100% | Testes locais; ensaio no aparelho pendente |
| 2560×1600@60 | 5.1 | 16:10 | 150% | Experimental; fluidez inferior no Tab S10 FE+ |
| 2880×1800@60 | 5.2 | 16:10 | 150% | Tab S10 FE+ nativo; experimental, ensaio pendente |
| 1280×800@60 | 4.1 | 16:10 | 100% | Modo leve; ensaio no aparelho pendente |
| 2160×1856@60 | 5.1 | 135:116 | 200% | Tela interna Fold 6; experimental, ensaio pendente |
| 1080×928@60 | 4.1 | 135:116 | 100% | Fold 6 leve; experimental, ensaio pendente |

A rota sintética local otimizada chegou a cerca de 60 AUs/s validadas nos dois
modos maiores, em 1800 quadros. São quadros codificados num socket local, sem
comprovar captura EVDI, USB ou apresentação Android a 60 fps. Os 33–34/s antigos
vieram da geração sintética serializada; não são teto fixo do produto.
A ocupação de GPU medida era global/compartilhada, não por encoder. O alvo
de bitrate continua 14 Mbit/s em todos os modos. Não há promessa de desempenho
real para os modos experimentais.

Preferências em `$XDG_CONFIG_HOME/segunda-tela/usb.conf` (padrão
`~/.config/segunda-tela/usb.conf`), somente dados:

```ini
mode=1920x1200@60
skip_prompt=false
scale.1920x1200@60=1
scale.2160x1856@60=2
```

Só aceita os sete modos, `true`/`false` e os quatro valores fechados de escala; o arquivo nunca é executado. Uma
preferência antiga sem escala usa o padrão por modo. Preferência inválida volta ao padrão e mostra a lista. Escolhas
confirmadas são gravadas atomicamente, com permissão 0600, antes de conectar,
e persistem mesmo se o tablet estiver indisponível. Reutilização automática
não grava nada. Para escolher outra vez, use **Escolher resolução** nas ações
do atalho (se o menu suportar), ou:

```sh
~/.local/bin/segunda-tela-usb --choose-mode
```

Confirme o modo e **Usar esta escala** para reativar as listas na próxima abertura.
O botão de reutilizar conserva modo + escala. Cancelar em qualquer janela preserva a preferência. Uma sessão ativa/porta ocupada é recusada
antes da seleção; não se altera a configuração durante o uso. Encerre a
sessão anterior de propósito antes de trocar modo. Atualize para o APK com
múltiplos modos junto da troca coordenada: o APK antigo (versão `0.1`) rejeita HELLO
diferente de 1200p; o modo nativo 2880×1800 exige APK `0.3` (3). O APK `0.2` (2) aceita os seis modos anteriores e recusa o modo nativo.

Rotação/mudança de tamanho no Fold recalcula o encaixe. Se o Android destruir
a Surface de vídeo, o app encerra de forma controlada e pede reconexão.
Dobrar/desdobrar e suporte do decoder ainda precisam de ensaio no Fold real.
A escala HiDPI é escolhida após a resolução (100/125/150/200%) e lembrada separadamente para cada modo.

### Pareamento lembrado

Digite o código de 8 dígitos só na primeira conexão de cada aparelho. O host
guarda então uma chave de 256 bits por aparelho em
`~/.config/segunda-tela/devices/` (modo 0600) e o app mantém a sua no Android
Keystore. As próximas sessões provam a posse da chave por desafio-resposta; a
chave nunca passa pelo cabo nem aparece em logs ou argumentos. Deixe o campo do
código vazio para usar a chave salva; digite um código para parear de novo. O
código é de uso único, vale 5 minutos e é trocado após 3 tentativas erradas (a
janela acompanha).

Esqueça aparelhos pela ação **Esquecer aparelhos** do atalho ou com
`~/.local/bin/segunda-tela-usb --forget-devices` (lista com data do pareamento e
último uso; um ou todos), e por **Esquecer este computador** no app. APK ou host
antigo cai no fluxo do código. Limites: um pareamento por aparelho; quem lê o
loopback durante o pareamento, ou roda como o seu usuário Linux, está fora do
modelo de ameaça. Detalhes e formato dos bytes:
[docs/USB-PAIRING.md](docs/USB-PAIRING.md). Exige APK `0.5` (5).

## Limitações e diagnóstico

- **60 Hz é o modo configurado**, sem comprovação de fps entregues/apresentados.
  Captura, GPU, decoder e compositor podem limitar a cadência. Este release
  não promete fps sustentados, latência óptica ou sincronismo de áudio.
- A troca de modo só vale na próxima sessão. Tablets de outra proporção podem
  mostrar barras; o app encaixa sem recortar. Modos e validação estão abaixo.
- Ao estender, o host pode reposicionar o eDP interno para `(0,0)` e EVDI à
  direita. Outros arranjos de monitores não foram validados. Alterar o layout
  durante a captura invalida a sessão e exige reconectar, para impedir captura
  sob um layout desconhecido.
- O fluxo de uso é **só vídeo**. Há áudio experimental na porta 5902, mas o
  launcher não o habilita nem cria esse túnel. Toque/teclado do tablet não
  controlam o Linux nesse modo.
- Plugin VA presente não comprova capacidade da GPU. Após instalar as
  dependências, `gst-inspect-1.0 vah264enc`, `gst-inspect-1.0 vapostproc` e
  `gst-inspect-1.0 h264parse` ajudam no diagnóstico. EVDI também exige módulo,
  biblioteca e acesso DRM corretos.
- Bloqueio de tela, cabo removido, autorização USB, app em segundo plano,
  mudança de layout ou falha do host podem encerrar a sessão. Só abra e
  reconecte após o encerramento anterior. Não há reconexão automática.

## Compilar e conferir sem instalar

Pacote Linux: Git, Bash, GNU tar e Python disponíveis, checkout limpo e
commitado:

```sh
./scripts/build-usb-bundle.sh /caminho/absoluto/de/saida
```

O script arquiva exatamente `HEAD`, registra o SHA completo em `SOURCE_COMMIT`
e gera um arquivo determinístico. Não instala no sistema nem acessa host
vivo/tablet.

Android: **JDK 17**, **SDK Android 34**, **Gradle 8.11.1** (AGP 8.7.3). O repo
não inclui Gradle wrapper. Use o mesmo checkout limpo do pacote Linux,
SDK instalado e cache de dependências já provisionado:

```sh
gradle --offline --no-daemon -p prototypes/usb-h264-android :app:assembleDebug :app:lintDebug
cp prototypes/usb-h264-android/app/build/outputs/apk/debug/app-debug.apk /caminho/absoluto/de/saida/segunda-tela-usb-android-debug.apk
cd /caminho/absoluto/de/saida
sha256sum segunda-tela-usb-linux-*.tar.gz segunda-tela-usb-android-debug.apk > SHA256SUMS
```

O APK não embute o SHA Git. Publique o commit completo, SHA256 do APK,
fingerprint do certificado e evidências de build junto aos dois artefatos.
`--offline` falha se as dependências não estiverem provisionadas. Veja
[preparação do release](docs/RELEASE-USB.md). Testes de hardware exigem
coordenação separada. Neste candidato, os mantenedores preservam o APK
registrado da etapa A enquanto a árvore Android for idêntica; notas registram
separadamente seu commit de build/hash e o commit do pacote Linux.

## Outros caminhos experimentais

- [USB VNC](docs/CABO-VNC.md): caminho legado framebuffer/JPEG com viewer
  VNC; separado deste app H.264 e de sua porta. Não é o fluxo 1200p diário.
- Wi-Fi Display / Miracast: CLI/UI legado, NetworkManager Wi-Fi P2P e WFD,
  interoperabilidade experimental. Veja [docs](docs/) e `segunda-tela --help`
  após instalar dos fontes via `scripts/install.sh` (instala dependências).
- [Protocolo técnico H.264](docs/USB-H264-PROTOTIPO.md): padrões sintéticos e
  procedimento de medição, desnecessários para uso normal.

Licença MIT; [LICENSE](LICENSE) e [NOTICE](NOTICE) descrevem os componentes.
Projeto independente, sem vínculo com Samsung ou DisplayLink.

O host aplica a escala escolhida somente na saída EVDI da sessão e valida o valor antes de capturar. Preserva posição e escala do painel interno. A CLI `--scale 1|1.25|1.5|2` substitui o padrão por modo.

Ensaio Fold 6 em 2160×1856/100%: Paulo relatou lentidão e desconexão após dobrar/desdobrar. O padrão agora é 200% para legibilidade. Os relato posterior confirmou que voltou à tela inicial sem aviso; recuperação da dobra permanece não validada. Escala altera tamanho lógico do conteúdo, não a quantidade de pixels codificados nem garante fluidez.

APK 0.4 (4) trata mudança de densidade junto de orientação/tamanho. Se o Android ainda recriar a Activity, restaura um aviso pedindo reconexão. Salva somente um booleano, sem código de pareamento nem reconexão automática. Não promete manter o stream vivo durante a dobra; o novo comportamento ainda requer ensaio no Fold. Referência: [mudanças de configuração Android](https://developer.android.com/guide/topics/resources/runtime-changes).
