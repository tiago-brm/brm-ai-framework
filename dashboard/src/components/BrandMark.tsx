import { useEffect, useState } from "react";
import brmLight from "@/assets/brm/logo-png.png";
import brmDark from "@/assets/brm/logo-png-branco.png";
import { getBaseUrl } from "@/api";

export type MarcaPublica = {
  nome_exibicao: string | null;
  logo_light: boolean;
  logo_dark: boolean;
};

const PADRAO: MarcaPublica = { nome_exibicao: null, logo_light: false, logo_dark: false };

export function useMarcaPublica() {
  const [marca, setMarca] = useState<MarcaPublica>(PADRAO);

  useEffect(() => {
    let ativa = true;
    fetch(`${getBaseUrl()}/api/brand`)
      .then((resposta) => (resposta.ok ? resposta.json() : Promise.reject()))
      .then((dados: MarcaPublica) => {
        if (ativa) setMarca(dados);
      })
      .catch(() => undefined);
    return () => {
      ativa = false;
    };
  }, []);

  return marca;
}

export function BrandMark({ dark, compact = false }: { dark: boolean; compact?: boolean }) {
  const marca = useMarcaPublica();
  const temLogo = dark ? marca.logo_dark || marca.logo_light : marca.logo_light;
  const origem = temLogo
    ? `${getBaseUrl()}/api/brand/logo/${dark ? "dark" : "light"}`
    : dark
      ? brmDark
      : brmLight;
  const [src, setSrc] = useState(origem);

  useEffect(() => setSrc(origem), [origem]);

  return (
    <div className={`brand-mark ${compact ? "brand-mark-compact" : ""}`}>
      <img
        src={src}
        onError={() => setSrc(dark ? brmDark : brmLight)}
        alt={marca.nome_exibicao ? `Logo de ${marca.nome_exibicao}` : "BRM Solutions"}
      />
      {marca.nome_exibicao && <span>{marca.nome_exibicao}</span>}
    </div>
  );
}

export function BrmFooter({ dark }: { dark: boolean }) {
  return (
    <footer className="brm-footer">
      <img src={dark ? brmDark : brmLight} alt="BRM Solutions" />
      <span>Tecnologia BRM Solutions</span>
    </footer>
  );
}
