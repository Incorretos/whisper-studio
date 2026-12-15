import re

def timestamp_to_ms(timestamp):
    """Converte timestamp SRT (00:01:23,456) para milissegundos"""
    try:
        time_part, ms_part = timestamp.split(',')
        h, m, s = map(int, time_part.split(':'))
        ms = int(ms_part)
        total_ms = (h * 3600000) + (m * 60000) + (s * 1000) + ms
        return total_ms
    except (AttributeError, TypeError, ValueError):
        return 0

def ms_to_timestamp(ms):
    """Converte milissegundos para timestamp SRT (00:01:23,456)"""
    hours = ms // 3600000
    ms %= 3600000
    minutes = ms // 60000
    ms %= 60000
    seconds = ms // 1000
    milliseconds = ms % 1000
    return f"{hours:02d}:{minutes:02d}:{seconds:02d},{milliseconds:03d}"

def fix_youtube_rolling_subtitles(srt_file):
    """
    Corrige legendas rolling E ajusta end_time para transição instantânea (v3.0)
    + Limpeza Inteligente de Texto Progressivo (v4.0)
    """
    try:
        with open(srt_file, 'r', encoding='utf-8-sig') as f:
            content = f.read()

        blocks = re.split(r'\n\n+', content.strip())
        subtitles = []
        previous_lines = []

        # PASSO 1: Remove duplicatas rolling
        for block in blocks:
            lines = block.strip().split('\n')
            if len(lines) < 3:
                continue

            timestamp_match = re.match(
                r'(\d{2}:\d{2}:\d{2},\d{3}) --> (\d{2}:\d{2}:\d{2},\d{3})',
                lines[1]
            )

            # Se não achar na linha 1, tenta fallback básico
            if not timestamp_match:
                 pass

            if timestamp_match:
                start_time = timestamp_match.group(1)
                end_time = timestamp_match.group(2)
                text_start_index = 2
            else:
                continue

            # Remove tags HTML e limpa linhas
            text_lines = [re.sub(r'<[^>]+>', '', line.strip())
                         for line in lines[text_start_index:] if line.strip()]

            # LÓGICA ANTI-ROLLING INTELIGENTE (v4.0):
            new_lines = []
            if previous_lines and text_lines:
                last_prev = previous_lines[-1].strip()
                first_curr = text_lines[0].strip()

                # Verifica se a atual COMEÇA com o texto da anterior (cobre repetição exata e crescimento)
                if first_curr.startswith(last_prev):
                    # Remove o trecho repetido do início
                    remainder = first_curr[len(last_prev):].strip()

                    if remainder:
                        # Se sobrou texto novo (ex: "para enxertar"), mantém ele
                        new_lines = [remainder] + text_lines[1:]
                    else:
                        # Se não sobrou nada (repetição exata), remove a linha
                        new_lines = text_lines[1:]
                else:
                    new_lines = text_lines
            else:
                new_lines = text_lines

            if new_lines:
                subtitles.append({
                    'start': start_time,
                    'end': end_time,
                    'text': '\n'.join(new_lines)
                })
                # Armazena o texto ORIGINAL deste bloco para comparar com o próximo
                previous_lines = text_lines

        # Remove duplicatas completas (chave = start + texto)
        unique_subs = []
        seen = set()
        for sub in subtitles:
            key = (sub['start'], sub['text'])
            if key not in seen:
                seen.add(key)
                unique_subs.append(sub)

        # PASSO 2: AJUSTA END_TIME PARA TRANSIÇÃO INSTANTÂNEA (v3.0)
        # remove qualquer overlap fazendo o fim da atual = inicio da próxima
        for i in range(len(unique_subs) - 1):
            current_sub = unique_subs[i]
            next_sub = unique_subs[i + 1]

            current_end_ms = timestamp_to_ms(current_sub['end'])
            next_start_ms = timestamp_to_ms(next_sub['start'])

            # Se overlap detectado (fim da atual > inicio da próxima)
            if current_end_ms > next_start_ms:
                # v3.0: Ajusta para terminar EXATAMENTE quando a próxima começa
                # Isso cria uma transição perfeita sem gap
                new_end_ms = next_start_ms

                # Garante duração mínima de segurança (ex: legenda de 100ms) caso o ajuste seja drástico
                current_start_ms = timestamp_to_ms(current_sub['start'])
                if new_end_ms <= current_start_ms:
                    new_end_ms = current_start_ms + 100

                current_sub['end'] = ms_to_timestamp(new_end_ms)

        # PASSO 3: Reconstrói SRT
        output = []
        for i, sub in enumerate(unique_subs, 1):
            output.append(str(i))
            output.append(f"{sub['start']} --> {sub['end']}")
            output.append(sub['text'])
            output.append('')

        with open(srt_file, 'w', encoding='utf-8') as f:
            f.write('\n'.join(output))

        return True

    except Exception as e:
        print(f"Erro ao corrigir {srt_file}: {e}")
        return False
