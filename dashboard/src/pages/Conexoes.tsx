import { useEffect, useState } from "react";
import { Eye, EyeOff, KeyRound, LoaderCircle, PlugZap, Trash2 } from "lucide-react";
import { api, type Conexao, type Conexoes as DadosConexoes } from "@/api";
import { Card, ErrorState } from "@/components/Card";
import { PageHeader } from "@/components/PageHeader";

function mensagem(falha: unknown) {
  return falha instanceof Error ? falha.message : "Não foi possível concluir.";
}

export type ConexoesCliente = Pick<typeof api, "listarConexoes" | "salvarConexao" | "removerConexao">;

function ConexaoCard({ conexao, indisponivel, recarregar, cliente }: {
  conexao: Conexao;
  indisponivel: boolean;
  recarregar: () => Promise<void>;
  cliente: ConexoesCliente;
}) {
  const [valor, setValor] = useState("");
  const [pin, setPin] = useState("");
  const [mostrar, setMostrar] = useState(false);
  const [erro, setErro] = useState<string | null>(null);
  const [status, setStatus] = useState<string | null>(null);
  const [salvando, setSalvando] = useState(false);

  async function salvar(e: React.FormEvent) {
    e.preventDefault();
    if (!valor.trim() || !pin) return;
    setSalvando(true);
    setErro(null);
    setStatus(null);
    try {
      await cliente.salvarConexao(conexao.nome, valor.trim(), pin);
      setValor("");
      setPin("");
      setStatus("Conexão salva.");
      await recarregar();
    } catch (falha) {
      setErro(mensagem(falha));
    } finally {
      setSalvando(false);
    }
  }

  async function remover() {
    if (!pin) {
      setErro("Informe seu PIN para remover.");
      return;
    }
    setSalvando(true);
    setErro(null);
    setStatus(null);
    try {
      await cliente.removerConexao(conexao.nome, pin);
      setPin("");
      setStatus("Conexão removida.");
      await recarregar();
    } catch (falha) {
      setErro(mensagem(falha));
    } finally {
      setSalvando(false);
    }
  }

  return (
    <Card title={conexao.rotulo} extra={<span className={conexao.configurado ? "badge-outline-success" : "badge-outline-warning"}>{conexao.configurado ? "Configurado" : "Falta"}</span>}>
      <form className="card-body space-y-4" onSubmit={salvar}>
        {conexao.dica && <p className="hint">{conexao.dica}</p>}
        {conexao.configurado && conexao.valor && <p className="rounded-md bg-muted p-3 text-sm break-all">Atual: {conexao.valor}</p>}
        <div>
          <label className="label" htmlFor={`valor-${conexao.nome}`}>Novo valor</label>
          <div className="flex gap-2">
            <input
              id={`valor-${conexao.nome}`}
              type={mostrar ? "text" : "password"}
              autoComplete="off"
              className="input"
              value={valor}
              disabled={indisponivel || salvando}
              onChange={(e) => setValor(e.target.value)}
            />
            <button className="btn btn-secondary shrink-0 px-3" type="button" onClick={() => setMostrar(!mostrar)} aria-label={mostrar ? "Ocultar valor" : "Mostrar valor"}>
              {mostrar ? <EyeOff size={18} aria-hidden="true" /> : <Eye size={18} aria-hidden="true" />}
            </button>
          </div>
        </div>
        <div>
          <label className="label" htmlFor={`pin-${conexao.nome}`}><KeyRound size={14} className="mr-1 inline" aria-hidden="true" />Seu PIN</label>
          <input id={`pin-${conexao.nome}`} type="password" inputMode="numeric" autoComplete="off" className="input" value={pin} disabled={indisponivel || salvando} onChange={(e) => setPin(e.target.value)} />
        </div>
        {erro && <p className="field-error" role="alert">{erro}</p>}
        {status && <p className="badge-outline-success" role="status">{status}</p>}
        <div className="conexoes-acoes flex flex-wrap gap-2">
          <button className="btn btn-primary" type="submit" disabled={indisponivel || salvando || !valor.trim() || !pin}>
            {salvando && <LoaderCircle size={16} className="animate-spin" aria-hidden="true" />}Salvar conexão
          </button>
          {conexao.configurado && <button className="btn btn-secondary" type="button" disabled={indisponivel || salvando || !pin} onClick={() => void remover()}><Trash2 size={16} aria-hidden="true" />Remover</button>}
        </div>
      </form>
    </Card>
  );
}

export function Conexoes({ cliente = api }: { cliente?: ConexoesCliente }) {
  const [dados, setDados] = useState<DadosConexoes | null>(null);
  const [erro, setErro] = useState<string | null>(null);

  async function carregar() {
    try {
      setErro(null);
      setDados(await cliente.listarConexoes());
    } catch (falha) {
      setErro(mensagem(falha));
    }
  }

  useEffect(() => { void carregar(); }, [cliente]);
  return (
    <>
      <PageHeader title="Conexões" description="Credenciais do cliente ficam cifradas e nunca aparecem novamente." icon={PlugZap} />
      <div className="grid max-w-3xl gap-4">
        {erro && <ErrorState>{erro}</ErrorState>}
        {dados && !dados.cofre_disponivel && <ErrorState>O cofre está em modo somente leitura. Configure BRM_CHAVE_MESTRA no deploy para alterar conexões.</ErrorState>}
        {dados?.conexoes.map((conexao) => <ConexaoCard key={conexao.nome} conexao={conexao} indisponivel={!dados.cofre_disponivel} recarregar={carregar} cliente={cliente} />)}
      </div>
    </>
  );
}
