# Whisper Studio

Aplicativo para Windows que permite baixar, reproduzir, converter e transcrever áudio e vídeo. A interface usa PySide6. O reconhecimento de voz roda em um processo separado.

## Como executar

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
- Em **Fila**, cole um link por linha. Cada item guarda o formato, a qualidade e a pasta escolhidos ao adicioná-lo.
- Em **Biblioteca**, clique na capa para reproduzir. O menu da mídia permite converter, transcrever e remover o registro sem apagar o arquivo. F5 atualiza a lista.
- Em **Facebook**, cole o código-fonte de uma publicação à qual você tem acesso ou abra o HTML salvo. Os links de mídia podem expirar.
- Em **Converter**, arraste um ou mais arquivos e escolha o formato de saída.
- Em **Transcrever**, selecione o modelo, o idioma e o dispositivo. É possível exportar em TXT, SRT ou VTT.
- Em **Atualizações**, consulte as versões locais e atualize os componentes de mídia e de voz.
- Em **Preferências**, escolha a pasta de downloads e, se necessário, uma sessão do navegador.

## Transcrição opcional

A primeira transcrição precisa de internet. O aplicativo prepara um ambiente isolado para Whisper e PyTorch e baixa o modelo escolhido se ele ainda não estiver disponível. A opção CPU ocupa menos espaço. A opção de GPU NVIDIA usa CUDA e pode baixar vários GB.

## Privacidade

O histórico, a fila e as preferências ficam no perfil local do Windows. Esses arquivos podem conter links privados e caminhos pessoais. Guarde exportações de cookies fora da pasta do código. Não compartilhe cookies, código-fonte de publicações, registros de download ou capturas da biblioteca.

## Organização

A entrada do programa é **Whisper Project.py**. A pasta **studio/ui** reúne as telas e o player. A pasta **studio/engine** contém o processamento de mídia, o leitor de publicações e o suporte a transcrição.
