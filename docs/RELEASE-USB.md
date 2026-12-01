# Candidato: seleção de resolução USB — tag a definir pelo CTO

Estado: código preparado/revisado em etapas; **não publicado**. O release
anterior `v0.4.0-usb-preview.1` usa 1200p fixo. Merge/tag/publicação ficam com
CTO após os ensaios autorizados; nenhum script deste candidato atualiza a
instalação viva automaticamente.

## Notas propostas

- Seleção antes da sessão por `zenity --list`, último modo pré-selecionado,
  preferência persistente e botão **Sempre <modo salvo> (salvo), sem perguntar**,
  que mostra e repete o modo salvo, não a linha destacada. Confirmar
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

| Modo | AVC High | Aspecto | Escala padrão | Situação |
|---|---|---| --- |---|
| 1920×1200@60 | 5.0 | 16:10 | 100% | Padrão; novo host ainda exige ensaio real |
| 1920×1080@60 | 4.2 | 16:9 | 100% | Aparelho não ensaiado; ensaio real pendente |
| 2560×1600@60 | 5.1 | 16:10 | 150% | Experimental; fluidez inferior no Tab S10 FE+ |
| 2880×1800@60 | 5.2 | 16:10 | 150% | Tab S10 FE+ nativo; experimental, ensaio pendente |
| 1280×800@60 | 4.1 | 16:10 | 100% | Leve; ensaio real pendente |
| 2160×1856@60 | 5.1 | 135:116 | 200% | Fold 6; experimental, ensaio real pendente |
| 1080×928@60 | 4.1 | 135:116 | 100% | Fold 6 leve; experimental, ensaio real pendente |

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
- APK distribuído como `segunda-tela-usb-android-debug.apk`, gerado na etapa C
  após subir para 0.4 (4), com recuperação explícita de sessão após recriação
  da Activity e o modo nativo 2880×1800. Substitui o 0.3 (3), que aceita
  o modo nativo mas perde o aviso de reconexão na dobra, além do
  0.2 (2) de b123386 (`7f48462d…`), que recusa o modo nativo, e o 0.1 (1),
  SHA256 `038633eb64ddd136228b9fdf7951526f8d9c69b35d62219dfa9be2332184a39e`.
  O código Android é o da etapa A; só `versionName`/`versionCode` mudaram.
- `SHA256SUMS` e `BUILD-INFO.txt` registram o commit de origem do tar.gz e do
  APK, a árvore Git Android e os comandos/evidências. Se a árvore Android mudar,
  reconstruir/revisar e registrar outro hash antes de publicar.
- APK debug, versionName 0.4/versionCode 4, pacote `br.segundatela.usb`, Android 11+,
  sem ABI nativa. Certificado SHA256
  `bfc088d36ebd0f5a3bdf86ed6d0aec15b87001c7fa962a222742ce4d1d88791b`.
  Sem assinatura/canal de produção. O APK antigo de 1200p fixo é a versão 0.1.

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

O host aplica a escala escolhida somente na saída EVDI da sessão e valida o valor antes de capturar. Preserva posição e escala do painel interno. A CLI `--scale 1|1.25|1.5|2` substitui o padrão por modo.

Ensaio Fold 6 em 2160×1856/100%: Paulo relatou lentidão e desconexão após dobrar/desdobrar. O padrão agora é 200% para legibilidade. Os relato posterior confirmou que voltou à tela inicial sem aviso; recuperação da dobra permanece não validada. Escala altera tamanho lógico do conteúdo, não a quantidade de pixels codificados nem garante fluidez.

APK 0.4 (4) trata mudança de densidade junto de orientação/tamanho. Se o Android ainda recriar a Activity, restaura um aviso pedindo reconexão. Salva somente um booleano, sem código de pareamento nem reconexão automática. Não promete manter o stream vivo durante a dobra; o novo comportamento ainda requer ensaio no Fold. Referência: [mudanças de configuração Android](https://developer.android.com/guide/topics/resources/runtime-changes).

Migração: preferências antigas sem entradas de escala adotam o padrão por modo, inclusive com «sem perguntar» ligado: 2560×1600/2880×1800 passam a 150% e 2160×1856 a 200%. Para mudar, use «Escolher resolução». Valores manuais fora da lista tornam a preferência inválida e reabrem o seletor; o arquivo original não é executado.
