import time
import subprocess
import os
import json
import shlex
from dotenv import load_dotenv

# Carrega as variáveis do arquivo .env
load_dotenv()

class TransferidorDeArquivosADB:
    def __init__(self, pasta_origem_android, pasta_destino_pc, arquivo_historico="historico_transferencias.json"):
        self.pasta_origem = pasta_origem_android
        self.pasta_destino = pasta_destino_pc
        self.arquivo_historico = arquivo_historico
        # Caminho do ADB
        self.adb_exe = os.path.join(os.getcwd(), 'platform-tools', 'adb.exe')
        # Carrega o histórico salvo ou inicia um set vazio
        self.arquivos_processados = self.carregar_historico()
    
    def run_adb(self, args, use_shell=False):
        """Executa comando ADB e retorna resultado. sem shell=True para evitar escape problems no Windows."""
        cmd = [self.adb_exe] + args
        try:
            resultado = subprocess.run(cmd, shell=use_shell, capture_output=True, text=True, encoding='utf-8', errors='replace')
            return resultado
        except Exception as e:
            print(f"❌ Erro ao executar ADB: {e}")
            return None

    def carregar_historico(self):
        """Lê o arquivo JSON do disco e retorna um conjunto (set)."""
        if os.path.exists(self.arquivo_historico):
            try:
                with open(self.arquivo_historico, 'r', encoding='utf-8') as f:
                    lista = json.load(f)
                    print(f"📦 Histórico carregado: {len(lista)} arquivos já processados anteriormente.")
                    return set(lista)
            except Exception as e:
                print(f"⚠️ Erro ao ler histórico, iniciando do zero: {e}")
        return set()

    def salvar_no_historico(self, nome_arquivo):
        """Adiciona o arquivo ao set e persiste no arquivo JSON imediatamente."""
        self.arquivos_processados.add(nome_arquivo)
        try:
            with open(self.arquivo_historico, 'w', encoding='utf-8') as f:
                # Convertemos o set para lista ordenada, pois JSON não suporta o tipo 'set' nativamente
                json.dump(sorted(list(self.arquivos_processados)), f, indent=4, ensure_ascii=False)
        except Exception as e:
            print(f"❌ Erro ao salvar histórico no disco: {e}")

    def listar_arquivos_android(self):
        # Escapa a pasta para o shell remoto
        pasta_escapada = shlex.quote(self.pasta_origem)
        resultado = self.run_adb(['shell', f'ls -1 {pasta_escapada}'])
        
        if resultado is None or resultado.returncode != 0:
            erro = resultado.stderr.strip() if resultado and resultado.stderr else 'Pasta não encontrada ou sem permissão'
            print(f"❌ Erro ao acessar {self.pasta_origem}: {erro}")
            return []
            
        return [linha.strip() for linha in resultado.stdout.splitlines() if linha.strip()]
    
    def verificar_pasta_acessivel(self):
        """Verifica se a pasta do Android é acessível no início."""
        # Escapa a pasta para o shell remoto
        pasta_escapada = shlex.quote(self.pasta_origem)
        resultado = self.run_adb(['shell', f'test -d {pasta_escapada}'])
        
        if resultado and resultado.returncode == 0:
            print(f"✅ Pasta do Android encontrada: {self.pasta_origem}")
            return True
        else:
            print(f"❌ Pasta do Android NÃO foi encontrada: {self.pasta_origem}")
            return False

    def obter_tamanho_arquivo(self, caminho_arquivo):
        # Escapa o caminho para o shell remoto (Android) usando shlex.quote
        caminho_escapado = shlex.quote(caminho_arquivo)
        resultado = self.run_adb(['shell', f'stat -c %s {caminho_escapado}'])
        
        if resultado and resultado.returncode == 0 and resultado.stdout.strip().isdigit():
            return int(resultado.stdout.strip())
        
        # Log do erro stat
        if resultado:
            print(f"   [DEBUG stat] returncode={resultado.returncode}, stdout='{resultado.stdout.strip()}', stderr='{resultado.stderr.strip()}'")
        
        # Fallback para ls se stat não funcionar
        resultado_ls = self.run_adb(['shell', f'ls -l {caminho_escapado}'])
        
        if resultado_ls and resultado_ls.returncode == 0:
            try:
                partes = resultado_ls.stdout.split()
                if len(partes) >= 5 and partes[4].isdigit():
                    return int(partes[4])
            except:
                pass
            
            print(f"   [DEBUG ls] stdout='{resultado_ls.stdout.strip()}'")
        else:
            if resultado_ls:
                print(f"   [DEBUG ls failed] returncode={resultado_ls.returncode}, stderr='{resultado_ls.stderr.strip()}'")
        
        return -1

    def aguardar_download_concluir(self, caminho_arquivo, nome_arquivo):
        tamanho_anterior = -1
        verificacoes_estaveis = 0
        
        while True:
            tamanho_atual = self.obter_tamanho_arquivo(caminho_arquivo)
            if tamanho_atual == -1: return False
                
            if tamanho_atual == tamanho_anterior and tamanho_atual > 0:
                verificacoes_estaveis += 1
                if verificacoes_estaveis >= 3: return True
            else:
                verificacoes_estaveis = 0
                
            tamanho_anterior = tamanho_atual
            time.sleep(2)

    def excluir_arquivo_android(self, caminho_arquivo):
        """Exclui o arquivo do Android após o download bem-sucedido."""
        try:
            # Escapa o caminho para o shell remoto
            caminho_escapado = shlex.quote(caminho_arquivo)
            resultado = self.run_adb(['shell', f'rm {caminho_escapado}'])
            
            if resultado and resultado.returncode == 0:
                return True
            else:
                erro = resultado.stderr.strip() if resultado and resultado.stderr else "erro desconhecido"
                print(f"⚠️ Aviso ao excluir {caminho_arquivo}: {erro}")
                return False
        except Exception as e:
            print(f"❌ Erro ao excluir arquivo: {e}")
            return False

    def transferir_arquivos(self):
        try:
            arquivos_no_celular = self.listar_arquivos_android()
            
            for nome_arquivo in arquivos_no_celular:
                if nome_arquivo.endswith(('.part', '.tmp')):
                    print(f"⏭️ Ignorado (download incompleto): {nome_arquivo}")
                    continue

                if nome_arquivo not in self.arquivos_processados:
                    caminho_origem_completo = f"{self.pasta_origem}/{nome_arquivo}"
                    
                    if not self.aguardar_download_concluir(caminho_origem_completo, nome_arquivo):
                        print(f"⏭️ Ignorado (tamanho não pôde ser verificado): {nome_arquivo}")
                        print(f"   └─ Caminho tentado: {caminho_origem_completo}")
                        continue
                    
                    print(f"⏳ Baixando: {nome_arquivo}...")
                    
                    resultado_pull = self.run_adb(['pull', caminho_origem_completo, self.pasta_destino])
                    
                    if resultado_pull and resultado_pull.returncode == 0:
                        # ✨ A mágica acontece aqui: salva no set E no arquivo JSON
                        self.salvar_no_historico(nome_arquivo)
                        print(f"✅ Sucesso e registrado: {nome_arquivo}")
                        
                        # Exclui o arquivo da pasta origem após download bem-sucedido
                        if self.excluir_arquivo_android(caminho_origem_completo):
                            print(f"🗑️ Arquivo excluído do Android: {nome_arquivo}\n")
                        else:
                            print(f"⚠️ Arquivo baixado mas não foi possível excluir do Android: {nome_arquivo}\n")
                    else:
                        erro = resultado_pull.stderr.strip() if resultado_pull and resultado_pull.stderr else "erro desconhecido"
                        print(f"❌ Erro ao copiar {nome_arquivo}: {erro}\n")
                else:
                    print(f"✓ Já no histórico (ignorado): {nome_arquivo}")
        
        except Exception as e:
            print(f"❌ Erro na rotina: {e}")

if __name__ == "__main__":
    origem_android = os.getenv("ORIGEM_ANDROID", "/sdcard/Android/media/com.bambuna.podcastaddict/podcast/Desinformação")
    destino_pc = os.getenv("DESTINO_PC", r"D:\Desinformacao")

    os.makedirs(destino_pc, exist_ok=True)

    # O terceiro parâmetro opcional define o nome do arquivo de banco de dados
    transferidor = TransferidorDeArquivosADB(origem_android, destino_pc)
    
    print(f"Worker com Persistência iniciado.")
    
    # Verifica se a pasta do Android é acessível
    if not transferidor.verificar_pasta_acessivel():
        print("⚠️ Verifique a conexão do dispositivo Android e a permissão da pasta.")
    
    try:
        while True:
            transferidor.transferir_arquivos()
            # Adicione esta linha para ver o script "respirando"
            print(f"[{time.strftime('%H:%M:%S')}] Verificando a pasta do celular...")
            time.sleep(10)
    except KeyboardInterrupt:
        print("\n✋ Worker finalizado.")