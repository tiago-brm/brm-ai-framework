import { useEffect, useState } from "react";
import { ImageUp, LoaderCircle, Trash2 } from "lucide-react";
import { api, ApiError, type MarcaCliente } from "@/api";
import { Card, ErrorState } from "@/components/Card";
import { PageHeader } from "@/components/PageHeader";

const VARIANTES = [
  { id: "light", titulo: "Tema claro", texto: "Usada em fundos claros." },
  { id: "dark", titulo: "Tema escuro", texto: "Opcional; sem ela, o logo claro é usado." },
] as const;

export function MarcaCliente() {
  const [marca, setMarca] = useState<MarcaCliente | null>(null);
  const [nome, setNome] = useState("");
  const [erro, setErro] = useState<string | null>(null);
  const [salvando, setSalvando] = useState(false);

  useEffect(() => {
    api
      .getMarcaCliente()
      .then((dados) => {
        setMarca(dados);
        setNome(dados.nome_exibicao || "");
      })
      .catch((falha) => setErro(falha instanceof Error ? falha.message : "Não foi possível carregar a marca."));
  }, []);

  async function salvarNome(e: React.FormEvent) {
    e.preventDefault();
    setSalvando(true);
    setErro(null);
    try {
      setMarca(await api.setNomeMarca(nome));
    } catch (falha) {
      setErro(falha instanceof Error ? falha.message : "Não foi possível salvar.");
    } finally {
      setSalvando(false);
    }
  }

  async function enviar(variante: "light" | "dark", arquivo: File | undefined) {
    if (!arquivo) return;
    setSalvando(true);
    setErro(null);
    try {
      setMarca(await api.enviarLogoMarca(variante, arquivo));
    } catch (falha) {
      setErro(falha instanceof ApiError ? falha.message : "Não foi possível enviar a imagem.");
    } finally {
      setSalvando(false);
    }
  }

  async function remover(variante: "light" | "dark") {
    setSalvando(true);
    setErro(null);
    try {
      setMarca(await api.removerLogoMarca(variante));
    } catch (falha) {
      setErro(falha instanceof Error ? falha.message : "Não foi possível remover a imagem.");
    } finally {
      setSalvando(false);
    }
  }

  return (
    <>
      <PageHeader title="Marca do cliente" description="Nome e logo apresentados no acesso e na Central de Ações." icon={ImageUp} />
      <div className="grid max-w-3xl gap-4">
        {erro && <ErrorState>{erro}</ErrorState>}
        <Card title="Nome de exibição">
          <form className="card-body flex flex-wrap items-end gap-3" onSubmit={salvarNome}>
            <div className="min-w-56 flex-1">
              <label htmlFor="nome-marca" className="label">Nome do cliente</label>
              <input id="nome-marca" className="input" maxLength={120} value={nome} onChange={(e) => setNome(e.target.value)} />
            </div>
            <button className="btn btn-primary" disabled={salvando} type="submit">
              {salvando && <LoaderCircle className="animate-spin" size={16} aria-hidden="true" />}
              Salvar
            </button>
          </form>
        </Card>
        {VARIANTES.map((variante) => {
          const existe = marca?.[`logo_${variante.id}`] ?? false;
          return (
            <Card key={variante.id} title={variante.titulo} extra={existe ? <span className="badge-outline-success">Enviado</span> : undefined}>
              <div className="card-body flex flex-wrap items-center gap-3">
                <p className="mr-auto text-muted-foreground">{variante.texto}</p>
                <label className="btn btn-secondary">
                  <ImageUp size={16} aria-hidden="true" />
                  Enviar imagem
                  <input className="sr-only" type="file" accept="image/png,image/jpeg,image/webp" disabled={salvando} onChange={(e) => void enviar(variante.id, e.target.files?.[0])} />
                </label>
                {existe && <button className="btn btn-ghost" type="button" disabled={salvando} onClick={() => void remover(variante.id)}><Trash2 size={16} aria-hidden="true" />Remover</button>}
              </div>
            </Card>
          );
        })}
        <p className="hint">PNG, JPG ou WebP, até 1 MB. O tipo é conferido pelo conteúdo do arquivo.</p>
      </div>
    </>
  );
}
