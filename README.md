# Whisper Studio 2.0

Aplicativo para Windows que permite baixar, reproduzir, converter e transcrever áudio e vídeo. A interface usa PySide6. O reconhecimento de voz roda em um processo separado.

## Baixar para Windows 64 bits

1. Baixe [Whisper-Studio-win64.zip](https://github.com/Incorretos/whisper-studio/releases/latest/download/Whisper-Studio-win64.zip).
2. Extraia a pasta **Whisper Studio** inteira. Mantenha a pasta **_internal** ao lado do executável.
3. Abra **Whisper Studio.exe**. O pacote já inclui Python, yt-dlp, FFmpeg e FFprobe. A transcrição é instalada no primeiro uso.

O aplicativo verifica se há versões novas do Whisper Studio. As ferramentas de download e conversão têm atualizações separadas. Se um site como o X parar de funcionar, abra **Atualizações → Atualizar yt-dlp** e tente baixar o vídeo novamente.

## Executar a partir do código-fonte

Use o Python 3.12 de 64 bits e deixe os executáveis do [FFmpeg e FFprobe](https://ffmpeg.org/download.html) e a versão independente do [yt-dlp](https://github.com/yt-dlp/yt-dlp/releases) no PATH do Windows.

Na pasta do projeto, execute no PowerShell.

~~~powershell
py -3.12 -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
.\.venv\Scripts\python.exe ".\Whisper Project.py"
~~~

Para abrir o aplicativo novamente, basta executar o último comando.

## Como usar

- Em **Baixar**, pressione Ctrl+V para iniciar o download ou Ctrl+Shift+V para ver a prévia. As opções adicionais incluem legendas e playlists.
- **Atividades** reúne a fila, as tarefas em execução, as falhas e os arquivos salvos. Cole um link por linha e pressione **Iniciar fila**. Arraste para reordenar ou use o menu do item para ajustar o formato e o destino. Downloads diretos começam sem iniciar os que você separou para depois.
- Ao colar um link já baixado, escolha entre localizar a mídia ou baixar de novo. O programa verifica o histórico e se o arquivo ainda existe. Em uma fila montada manualmente, o item repetido fica identificado.
- Na **Biblioteca**, clique na capa para reproduzir, marque a estrela para favoritar ou abra o menu para organizar coleções. Use Ctrl ou Shift com clique para selecionar arquivos. Ctrl+C copia os arquivos, F2 renomeia a mídia e o menu permite mover para a Lixeira. Arraste uma capa para outro aplicativo que aceite arquivos. Em **Abrir pasta**, o Explorador seleciona a mídia.
- Para procurar cópias idênticas, abra o menu da biblioteca e use **Localizar arquivos idênticos**. O programa compara o conteúdo em segundo plano. A análise de duração e resolução também acontece sob demanda.
- Em **Facebook**, cole o código-fonte de uma publicação à qual você tem acesso ou abra o HTML salvo. Os links de mídia podem expirar.
- Em **Converter**, arraste um ou mais arquivos e escolha o formato de saída.
- Em **Transcrever**, selecione o modelo, o idioma e o dispositivo. É possível exportar em TXT, SRT ou VTT.
- Em **Atualizações**, consulte as versões do aplicativo e dos componentes de mídia e de voz. A build para Windows verifica diariamente a última versão estável no GitHub, se essa opção estiver ativa. A instalação pede confirmação e guarda a versão anterior.
- Em **Preferências**, ajuste o número de downloads simultâneos de 1 a 5, o limite por link e as tentativas do yt-dlp. O padrão é dois downloads. Para preservar o identificador do site no nome do arquivo, desligue a limpeza automática.
- Em **Preferências**, escolha a pasta de downloads e, se necessário, uma sessão do navegador.

## Uso em segundo plano

Ative a bandeja e os atalhos globais em **Preferências**. Ambos começam desativados. Os atalhos sugeridos são Ctrl+Alt+V para baixar, Ctrl+Alt+A para extrair áudio, Ctrl+Alt+F para adicionar à fila e Ctrl+Alt+O para localizar a última mídia salva na pasta atual. Com a bandeja ativa, escolha **Sair** no menu do ícone para encerrar.

Os links comuns interrompidos voltam para a fila ao reabrir o programa. Clique em **Iniciar fila** para continuar. A retomada de partes do arquivo depende do servidor. O programa evita gravar páginas HTML e links temporários identificados. Para descartar uma tentativa e suas partes, remova o item da fila.

## Transcrição opcional

A primeira transcrição precisa de internet. O aplicativo prepara um ambiente isolado para Whisper e PyTorch e baixa o modelo escolhido se ele ainda não estiver disponível. A opção CPU ocupa menos espaço. A opção de GPU NVIDIA usa CUDA e pode baixar vários GB.

## Privacidade

O histórico, a fila e as preferências ficam no perfil local do Windows. Esses arquivos podem conter links privados e caminhos pessoais. Guarde exportações de cookies fora da pasta do código. Não compartilhe cookies, código-fonte de publicações, registros de download ou capturas da biblioteca.

## Organização

A entrada do programa é **Whisper Project.py**. A pasta **studio/ui** reúne as telas e o player. A pasta **studio/engine** contém o processamento de mídia, o leitor de publicações e o suporte a transcrição.
