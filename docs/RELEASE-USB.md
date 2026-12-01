# Candidato: seleção de resolução USB — tag a definir pelo CTO

Estado: código preparado/revisado em etapas; **não publicado**. O release
anterior `v0.4.0-usb-preview.1` usa 1200p fixo. Merge/tag/publicação ficam com
CTO após os ensaios autorizados; nenhum script deste candidato atualiza a
instalação viva automaticamente.

## Notas propostas

- Seleção antes da sessão por `zenity --list`, último modo pré-selecionado,
  preferência persistente e opção **Usar o último sem perguntar**. Essa opção
  reutiliza o último salvo indicado, não uma nova linha destacada. Confirmar
  **Usar este modo** salva a seleção e volta a perguntar nas próximas vezes.
- Preferência de dados em `$XDG_CONFIG_HOME/segunda-tela/usb.conf` (padrão
  `~/.config/segunda-tela/usb.conf`), mode e skip_prompt, validação fechada e
  gravação atômica 0600. Inválida → padrão com seleção. Cancelar preserva arquivo
  e não inicia ADB/host. Arquivo é salvo ao confirmar, antes de conectar.
- `--choose-mode` e ação **Escolher resolução** no novo atalho permitem
  mudar/reabilitar seleção. Sessão ativa/porta ocupada bloqueiam antes da
  seleção, sem alterar a configuração. Não há troca de resolução ao vivo.
- O pacote Linux segue `.tar.gz` de fontes, instalador por usuário sem sudo,
  Python 3.10+, COSMIC Wayland/EVDI/libevdi/GStreamer VA/ADB/Zenity do sistema.
  Arquitetura de uso validada anteriormente: x86_64. Outros desktops/VA drivers
  não provados. Instalador continua recusando sobrescrever atalhos existentes;
  conserva preferências externas ao pacote.

| Modo | AVC High | Aspecto | Situação |
|---|---|---|---|
| 1920×1200@60 | 5.0 | 16:10 | Padrão; novo host ainda exige ensaio real |
| 1920×1080@60 | 4.2 | 16:9 | Aparelho não ensaiado; ensaio real pendente |
| 2560×1600@60 | 5.1 | 16:10 | Experimental; ensaio real pendente |
| 1280×800@60 | 4.1 | 16:10 | Leve; ensaio real pendente |
| 2160×1856@60 | 5.1 | 135:116 | Fold 6; experimental, ensaio real pendente |
| 1080×928@60 | 4.1 | 135:116 | Fold 6 leve; experimental, ensaio real pendente |

APK recebe W/H/FPS do HELLO, valida lista, formato/nível e capacidade por
hardware. Imagem se encaixa pela proporção sem crop. Configuração/rotação
recalcula bounds; Surface perdida exige reconectar. Dobra no Fold não ensaiada.
O APK antigo rejeita modos diferentes de 1200p: atualizar host/APK de forma
coordenada. Toque só mostra controles; não há entrada remota neste modo.
Áudio segue experimental, sem uso/túnel 5902 no launcher.

## Evidência e bloqueio de troca da sessão de uso

A rota local otimizada (bola desacoplada, VPP+encoder VA e socketpair) chegou
a aproximadamente 60 AUs/s nos modos grandes em 1800 quadros; baseline 1200p
preservado. O antigo 33–34/s era resultado do ensaio serial, sem demonstrar teto
fixo do produto. São AUs produzidas/validadas, não apresentação no Android;
GPU era medida global/compartilhada. Não prometer 60 fps sustentados no tablet.

**VAMemory altera também o caminho EVDI 1920×1200 diário. É obrigatório ensaio
real autorizado antes de substituir o host em uso.** Só o driver VA AMD local
foi exercitado; não se prova outro driver. Aplicação dos EDIDs (incluindo os
CVT-RB 135:116), HiDPI, captura/guard, cabo, decoder/painel e dobra continuam
pendentes. Não trocar host/atalho/symlink/APK em uso para preparar o release.

## Artefatos e origem

- Linux: `segunda-tela-usb-linux-<12 dígitos SHA>.tar.gz`, contém SOURCE_COMMIT.
- APK distribuído como `segunda-tela-usb-android-debug.apk`: mesmo arquivo
  canônico registrado da etapa A (`segunda-tela-usb-modes-A-debug.apk`),
  SHA256 `aeb6a4e19991625cd97679f200ae2266ceffbb592dfa4d494b86286f062a5bc9`,
  build fonte `7be70b464b8ad4c4c008a9ffa0d854843191d41d`.
- `SHA256SUMS` e `BUILD-INFO.txt` registram separadamente commit Linux e origem
  do APK, árvore Git Android idêntica e comandos/evidências. Não afirmar que o
  APK foi reconstruído no commit Linux novo. Se a árvore Android mudar,
  reconstruir/revisar e registrar outro hash antes de publicar.
- APK debug, versionName 0.1/versionCode 1, pacote `br.segundatela.usb`, Android 11+,
  sem ABI nativa. Certificado SHA256
  `bfc088d36ebd0f5a3bdf86ed6d0aec15b87001c7fa962a222742ce4d1d88791b`.
  Sem assinatura/canal de produção. A versão 0.1 sozinha não identifica os modos.

Manter o APK registrado, mesmo se outro build da mesma árvore gerar ZIP
byte-diferente. Publicar hash do arquivo efetivamente distribuído; não incluir
chaves de assinatura, códigos de pareamento ou logs da sessão real.

## Verificação isolada

Testar preferência válida/inválida, Cancelar, reutilização, seleção forçada,
recusa por porta ativa, passagem do modo ao host e cleanup; ADB/Zenity/host
simulados. Instalar pacote somente em HOME/XDG temporários, conferir ambas as
ações do `.desktop`, caminhos especiais, help/import e preferência fora do
pacote. Nenhum comando de uso real durante essa checagem. Verificar tar
reproduzível, SOURCE_COMMIT, APK canônico/assinatura e checksums.
