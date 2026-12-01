# Candidato USB — proposta v0.4.0-usb-preview.1

Estado: preparar/revisar; **não publicado**. Não existe release anterior no
momento da preparação. A tag é uma proposta e não foi criada. O CTO decide
publicação e alvo da tag após revisão/merge; não apontar a uma revisão que
difira da origem dos artefatos sem reconstruí-los e atualizar seus hashes.

## Notas propostas

- Primeiro pacote Linux USB H.264 com launcher e instalador por usuário,
  independente de checkout/caminhos pessoais. Arquivo `.tar.gz` de fontes,
  destinado ao Linux x86_64 com COSMIC Wayland, EVDI/libevdi e encoder VA.
- APK Android 11+ de depuração, pacote `br.segundatela.usb`, versão 0.1 (1),
  sem ABI nativa específica. Não é assinatura de produção; manter compatibilidade
  de certificado nas atualizações.
- Monitor estendido fixo 1920×1200, 60 Hz configurados, imagem 16:10, pareamento
  de 8 dígitos e tela cheia. Uso prolongado relatado por Paulo no Tab S10 FE;
  não constitui medição de fps sustentados.
- Reinício imediato após encerrar não confunde TIME_WAIT com host ativo;
  o probe reutiliza endereço, mas continua recusando LISTEN existente. Atalho
  trata escapes de caminhos especiais; código passa ao Zenity por stdin,
  sem aparecer no argv.
- Só imagem no fluxo principal. Áudio, VNC e Miracast seguem experimentais.
  Seleção de resolução continua futura (#4).

## Artefatos esperados

- `segunda-tela-usb-linux-<12 dígitos SHA>.tar.gz`
- `segunda-tela-usb-android-debug.apk`
- `SHA256SUMS` com os dois arquivos
- `BUILD-INFO.txt`: commit completo, árvore Android, comandos/ferramentas,
  limitações e fingerprint do certificado. Não incluir chaves privadas,
  códigos de pareamento ou logs da sessão de uso.

Gerar ambos do mesmo commit limpo. O arquivo Linux contém `SOURCE_COMMIT`.
O APK não embute SHA; a origem é atestada pelo build e manifesto externo.
O versionName Android e a versão Python legada não são a tag deste candidato.
O pacote inclui LICENSE/NOTICE; dependências de sistema não são redistribuídas.

## Verificação isolada

1. Build Android `assembleDebug` e `lintDebug` offline com ferramentas existentes.
2. `apksigner verify --verbose --print-certs` no APK, registrar fingerprint.
3. Testes unitários USB/EVDI/layout sem rede real, tela ou dispositivos.
4. Extrair Linux em temporário; executar instalador com HOME e XDG_DATA_HOME
   temporários, verificar atalho, importação e `--help` do launcher. Não
   iniciar sessão. Testar recusa de sobrescrita e paths com espaços.
5. Simular ADB/host/Zenity em testes; verificar que falhas não removem túnel
   alheio e que host/janela encerrados são apenas os criados pelo launcher.
6. Repetir build Linux em outro diretório e comparar SHA256; conferir conteúdo,
   SOURCE_COMMIT, ausência de caminhos pessoais e material sensível.

O teste isolado não comprova instalação em distro limpa, encoder em outra
GPU, decoder em outro tablet, integração real do novo launcher nem taxa de
quadros. Nenhum setup EVDI, APK, tela, rede real ou sessão em uso deve ser
alterado nesta preparação. O teste de uso anterior validou o caminho de
vídeo, não este empacotador novo.
