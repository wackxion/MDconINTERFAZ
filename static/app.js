"use strict";

const $ = (id) => document.getElementById(id);
const MARCAS = {
  pendiente: "En espera",
  convirtiendo: "Convirtiendo…",
  ok: "Convertido",
  ocr: "Leído con OCR",
  vacio: "Sin texto",
  error: "No convertido",
  detenido: "Detenido",
};
const MAX_VISTA = 200_000;
const CERRADA = "La aplicación está cerrada. Volvé a abrirla.";

let enVentana = false; // o en el navegador, si a Windows le falta WebView2
let trabajo = null; // { id, nombre, archivos, filas, conteo, hechos, detener, enCurso }

/* ---------- Comunicación con el servidor local ---------- */

async function api(ruta, opciones = {}) {
  const respuesta = await fetch(ruta, {
    ...opciones,
    headers: { "X-MDconINTERFAZ": "1", ...opciones.headers },
  });
  if (!respuesta.ok) {
    const datos = await respuesta.json().catch(() => ({}));
    throw new Error(datos.mensaje || `El servidor respondió con el error ${respuesta.status}.`);
  }
  return respuesta;
}

async function servidorVivo() {
  try {
    return (await fetch("/api/ping", { cache: "no-store" })).ok;
  } catch {
    return false;
  }
}

function avisar(texto) {
  $("aviso").textContent = texto || "";
  $("aviso").hidden = !texto;
}

/* ---------- Juntar los archivos elegidos ---------- */

const archivoDe = (entrada) => new Promise((ok, mal) => entrada.file(ok, mal));

async function hijosDe(carpeta) {
  const lector = carpeta.createReader();
  const hijos = [];
  // readEntries entrega de a tandas; hay que pedir hasta que venga vacía.
  for (;;) {
    const tanda = await new Promise((ok, mal) => lector.readEntries(ok, mal));
    if (!tanda.length) return hijos;
    hijos.push(...tanda);
  }
}

async function recorrer(entrada, lista) {
  const ruta = entrada.fullPath.replace(/^\//, "");
  if (entrada.isFile) {
    lista.archivos.push({ ruta, archivo: await archivoDe(entrada) });
    return;
  }
  const hijos = await hijosDe(entrada);
  if (!hijos.length) lista.carpetas.push(ruta);
  for (const hijo of hijos) await recorrer(hijo, lista);
}

async function desdeArrastre(transferencia) {
  // Las entradas se piden todas antes del primer await: después el navegador las borra.
  const entradas = [...transferencia.items].map((i) => i.webkitGetAsEntry?.()).filter(Boolean);
  const lista = { archivos: [], carpetas: [] };
  for (const entrada of entradas) await recorrer(entrada, lista);
  return lista;
}

function desdeSelector(entrada) {
  const archivos = [...entrada.files].map((archivo) => ({
    ruta: archivo.webkitRelativePath || archivo.name,
    archivo,
  }));
  entrada.value = "";
  return { archivos, carpetas: [] };
}

/* En la ventana propia, la carpeta se elige con el selector de Windows y el programa la
   lee del disco. En el navegador se manda desde la página. */
async function elegirCarpeta() {
  if (!enVentana) {
    $("entrada-carpeta").click();
    return;
  }
  avisar("");
  $("elegir-carpeta").disabled = $("elegir-archivos").disabled = true;
  let elegida;
  try {
    elegida = await (await api("/api/elegir-carpeta", { method: "POST" })).json();
  } catch (error) {
    avisar((await servidorVivo()) ? error.message : CERRADA);
    return;
  } finally {
    $("elegir-carpeta").disabled = $("elegir-archivos").disabled = false;
  }
  if (!elegida.id) return;
  const { id, archivos, carpetas, ilegibles } = elegida;
  const conversion = convertir({ archivos: archivos.map((ruta) => ({ ruta })), carpetas, elegida: id });
  if (ilegibles.length) avisar(`Windows no dejó abrir estas carpetas: ${ilegibles.join(", ")}. El resto se convierte igual.`);
  await conversion;
}

/* ---------- Conversión ---------- */

async function convertir(lista) {
  avisar("");
  if (!lista.archivos.length) {
    avisar("No hay archivos para convertir: lo que elegiste está vacío.");
    return;
  }

  let datos;
  try {
    const respuesta = await api("/api/trabajos", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ archivos: lista.archivos.map((a) => a.ruta), carpetas: lista.carpetas }),
    });
    datos = await respuesta.json();
  } catch (error) {
    avisar((await servidorVivo()) ? error.message : CERRADA);
    return;
  }

  trabajo = {
    ...datos,
    filas: new Map(),
    conteo: { ok: 0, ocr: 0, vacio: 0, error: 0, detenido: 0 },
    hechos: 0,
    motivos: {}, // fallas que solo conoce el navegador; van al informe
    detener: false,
    enCurso: true,
  };
  mostrarTrabajo();

  const cola = [...trabajo.archivos];
  const atender = async () => {
    while (cola.length) {
      const item = cola.shift();
      if (trabajo.detener) {
        marcar(item, "detenido");
        continue;
      }
      marcar(item, "convirtiendo");
      try {
        const delDisco = lista.elegida ? `?elegida=${lista.elegida}&fuente=${item.fuente}` : "";
        const respuesta = await api(`/api/trabajos/${trabajo.id}/archivos/${item.i}${delDisco}`, {
          method: "PUT",
          headers: { "Content-Type": "application/octet-stream" },
          body: lista.archivos[item.fuente].archivo,
        });
        const resultado = await respuesta.json();
        marcar(item, resultado.estado, resultado.mensaje);
      } catch {
        if (await servidorVivo()) {
          const motivo =
            "No se pudo leer: se movió, lo tiene bloqueado otro programa o su ruta completa supera los 260 caracteres.";
          trabajo.motivos[item.i] = motivo;
          marcar(item, "error", motivo);
        } else {
          trabajo.detener = true;
          marcar(item, "detenido");
          avisar("La aplicación se cerró durante la conversión. Volvé a abrirla y cargá los archivos otra vez.");
        }
      }
    }
  };
  await Promise.all(Array.from({ length: trabajo.paralelos }, atender));
  await terminar();
}

async function terminar() {
  trabajo.enCurso = false;
  try {
    await api(`/api/trabajos/${trabajo.id}/cerrar`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ motivos: trabajo.motivos }),
    });
  } catch {
    // Si el servidor se cerró, el aviso ya está en pantalla.
  }
  $("detener").hidden = true;
  $("progreso").hidden = true;
  $("nueva").hidden = false;
  const convertidos = trabajo.conteo.ok + trabajo.conteo.ocr;
  $("abrir").hidden = $("zip").hidden = $("ruta").hidden = !convertidos;
  $("nota-ocr").hidden = !trabajo.conteo.ocr;
  $("filtro").hidden = !(trabajo.conteo.error + trabajo.conteo.vacio);
  actualizarResumen();
}

/* ---------- Pantalla ---------- */

const plural = (n, uno, varios) => `${n.toLocaleString("es-AR")} ${n === 1 ? uno : varios}`;

function actualizarResumen() {
  const { conteo, hechos, archivos, enCurso, detener, omitidos } = trabajo;
  $("progreso").value = hechos / Math.max(archivos.length, 1);
  if (enCurso) {
    const cuenta = `${hechos.toLocaleString("es-AR")} de ${plural(archivos.length, "archivo", "archivos")}`;
    $("estado").textContent = detener ? `Deteniendo… ${cuenta}` : cuenta;
    return;
  }
  const partes = [plural(conteo.ok + conteo.ocr, "archivo convertido", "archivos convertidos")];
  if (conteo.ocr) partes[0] += ` (${conteo.ocr.toLocaleString("es-AR")} con OCR)`;
  if (conteo.vacio) partes.push(`${conteo.vacio.toLocaleString("es-AR")} sin texto`);
  if (conteo.error) partes.push(plural(conteo.error, "no se pudo convertir", "no se pudieron convertir"));
  if (conteo.detenido) partes.push(plural(conteo.detenido, "quedó sin procesar", "quedaron sin procesar"));
  if (omitidos) partes.push(plural(omitidos, "archivo del sistema omitido", "archivos del sistema omitidos"));
  $("estado").textContent = partes.join(", ");
}

function marcar(item, estado, mensaje) {
  const fila = trabajo.filas.get(item.i);
  fila.dataset.estado = estado;
  fila.querySelector(".marca").textContent = MARCAS[estado];
  if (estado === "convirtiendo") return;

  trabajo.conteo[estado] += 1;
  trabajo.hechos += 1;
  if (estado === "ok" || estado === "ocr") {
    fila.disabled = false;
  } else {
    fila.querySelector(".destino").textContent = "";
    if (mensaje) {
      const motivo = elemento("span", "motivo nombre", mensaje);
      fila.append(motivo);
    }
  }
  actualizarResumen();
}

function elemento(etiqueta, clase, texto) {
  const nodo = document.createElement(etiqueta);
  nodo.className = clase;
  if (texto !== undefined) nodo.textContent = texto;
  return nodo;
}

function armarArbol() {
  const raiz = { carpetas: new Map(), archivos: [] };
  const bajar = (partes) =>
    partes.reduce((nodo, parte) => {
      if (!nodo.carpetas.has(parte)) nodo.carpetas.set(parte, { carpetas: new Map(), archivos: [] });
      return nodo.carpetas.get(parte);
    }, raiz);

  for (const item of trabajo.archivos) {
    const partes = item.origen.split("/");
    const nombre = partes.pop();
    bajar(partes).archivos.push({ item, nombre });
  }
  for (const carpeta of trabajo.carpetas) bajar(carpeta.split("/"));

  const orden = new Intl.Collator("es", { numeric: true, sensitivity: "base" }).compare;
  const dibujar = (nodo, nivel) => {
    const salida = document.createDocumentFragment();
    for (const nombre of [...nodo.carpetas.keys()].sort(orden)) {
      const carpeta = elemento("details", "carpeta");
      carpeta.open = true;
      const titulo = elemento("summary", "fila");
      titulo.style.setProperty("--nivel", nivel);
      titulo.append(elemento("span", "nombre", nombre), elemento("span", "nombre destino", nombre));
      carpeta.append(titulo, dibujar(nodo.carpetas.get(nombre), nivel + 1));
      salida.append(carpeta);
    }
    for (const { item, nombre } of nodo.archivos.sort((a, b) => orden(a.nombre, b.nombre))) {
      const fila = elemento("button", "fila archivo");
      fila.type = "button";
      fila.disabled = true;
      fila.dataset.estado = "pendiente";
      fila.style.setProperty("--nivel", nivel);
      fila.append(
        elemento("span", "nombre", nombre),
        elemento("span", "nombre destino", item.destino.split("/").pop()),
        elemento("span", "marca", MARCAS.pendiente),
      );
      fila.addEventListener("click", () => verArchivo(item));
      trabajo.filas.set(item.i, fila);
      salida.append(fila);
    }
    return salida;
  };
  $("arbol").replaceChildren(dibujar(raiz, 0));
}

function mostrarTrabajo() {
  $("nombre").textContent = trabajo.nombre;
  $("ruta").textContent = trabajo.ruta;
  $("ruta").hidden = true;
  $("detener").hidden = false;
  $("detener").disabled = false;
  $("progreso").hidden = false;
  for (const id of ["abrir", "zip", "nueva", "filtro", "vista", "nota-ocr"]) $(id).hidden = true;
  $("solo-problemas").checked = false;
  $("arbol").classList.remove("solo-problemas");
  armarArbol();
  actualizarResumen();
  $("inicio").hidden = true;
  $("trabajo").hidden = false;
}

async function verArchivo(item) {
  const direccion = `/api/trabajos/${trabajo.id}/archivos/${item.i}`;
  let texto;
  try {
    texto = await (await api(direccion)).text();
  } catch (error) {
    avisar((await servidorVivo()) ? error.message : CERRADA);
    return;
  }
  document.querySelector(".elegida")?.classList.remove("elegida");
  trabajo.filas.get(item.i).classList.add("elegida");
  $("vista").dataset.texto = "";
  $("vista-nombre").textContent = item.destino.split("/").pop();
  $("vista-texto").textContent =
    texto.length > MAX_VISTA
      ? texto.slice(0, MAX_VISTA) + "\n\n[La vista previa corta acá. El archivo guardado está completo.]"
      : texto;
  $("vista-texto").scrollTop = 0;
  $("copiar").textContent = "Copiar";
  $("copiar").onclick = async () => {
    await navigator.clipboard.writeText(texto);
    $("copiar").textContent = "Copiado";
  };
  $("bajar").href = `${direccion}?descargar=1`;
  $("bajar").dataset.archivo = item.i;
  $("bajar").textContent = "Descargar";
  $("vista").hidden = false;
}

/* La ventana propia no tiene descargas como un navegador: abre "Guardar como". */
async function guardarComo(boton, archivo) {
  avisar("");
  try {
    const respuesta = await api(`/api/trabajos/${trabajo.id}/guardar${archivo}`, { method: "POST" });
    if (!(await respuesta.json()).guardado) return;
    const texto = boton.id === "zip" ? "Descargar ZIP" : "Descargar";
    boton.textContent = "Guardado";
    setTimeout(() => (boton.textContent = texto), 2500);
  } catch (error) {
    avisar((await servidorVivo()) ? error.message : CERRADA);
  }
}

function cerrarVista() {
  $("vista").hidden = true;
  document.querySelector(".elegida")?.classList.remove("elegida");
}

/* ---------- Versión y actualizaciones ---------- */

async function verEstado() {
  const { version, instalada, ventana } = await (await api("/api/estado")).json();
  $("version").textContent = `Versión ${version}`;
  $("salir").hidden = ventana; // la ventana propia se cierra con su cruz
  enVentana = ventana;
  if (ventana) abrirTutorialEnVentana();
  // Son consultas independientes: si una tarda o falla, la otra sigue.
  api("/api/actualizacion?buscar=1")
    .then((r) => r.json())
    .then((datos) => mostrarActualizacion(datos, version, instalada))
    .catch(() => {});
  api("/api/ocr")
    .then((r) => r.json())
    .then(({ idioma }) => mostrarOcr(idioma))
    .catch(() => {});
}

function abrirTutorialEnVentana() {
  for (const enlace of document.querySelectorAll('a[href^="/static/tutorial.html"]')) {
    enlace.addEventListener("click", (e) => {
      e.preventDefault();
      api(`/api/tutorial?seccion=${enlace.hash.slice(1)}`, { method: "POST" }).catch(() => {});
    });
  }
}

function mostrarOcr(idioma) {
  if (idioma?.startsWith("es")) return;
  $("falta-ocr-detalle").textContent = idioma
    ? "Las fotos y los escaneos se van a leer en otro idioma, con más errores en acentos y eñes."
    : "Todo funciona, salvo las fotos y los PDF escaneados.";
  $("falta-ocr").hidden = false;
}

function mostrarActualizacion(datos, version, instalada) {
  const { estado } = datos;
  $("version").textContent =
    `Versión ${version}` + ({ al_dia: ", al día", sin_datos: ". No se pudo verificar si hay una nueva" }[estado] ?? "");
  $("actualizacion").hidden = estado === "al_dia" || estado === "sin_datos";
  if ($("actualizacion").hidden) return;

  const ocupada = estado === "descargando" || estado === "instalando";
  $("act-titulo").textContent = {
    disponible: `Hay una versión nueva: ${datos.version}`,
    descargando: `Descargando la versión ${datos.version}…`,
    instalando: `Instalando la versión ${datos.version}…`,
    error: "No se pudo actualizar",
  }[estado];
  $("act-detalle").textContent = {
    disponible: datos.novedades,
    descargando: "Podés seguir viendo tus resultados mientras tanto.",
    instalando: "La aplicación se va a cerrar y se vuelve a abrir sola.",
    error: datos.mensaje,
  }[estado];
  $("act-progreso").hidden = estado !== "descargando";
  $("act-progreso").value = datos.progreso ?? 0;
  $("actualizar").hidden = $("despues").hidden = ocupada;
  $("actualizar").textContent = !instalada ? "Ver en GitHub" : estado === "error" ? "Reintentar" : "Actualizar";
  $("actualizar").onclick = async () => {
    if (!instalada) return void open(datos.pagina, "_blank", "noopener");
    if (trabajo?.enCurso) return avisar("Esperá a que termine la conversión para actualizar.");
    avisar("");
    try {
      const respuesta = await api("/api/actualizacion", { method: "POST" });
      mostrarActualizacion(await respuesta.json(), version, instalada);
    } catch (error) {
      avisar((await servidorVivo()) ? error.message : CERRADA);
    }
  };
  if (ocupada) {
    setTimeout(async () => {
      try {
        const respuesta = await api("/api/actualizacion");
        mostrarActualizacion(await respuesta.json(), version, instalada);
      } catch {
        // Se cerró para instalarse: queda el último mensaje.
      }
    }, 700);
  }
}

/* ---------- Eventos ---------- */

$("despues").addEventListener("click", () => {
  $("actualizacion").hidden = true;
});
$("salir").addEventListener("click", async () => {
  if (trabajo?.enCurso && !confirm("Hay una conversión en curso. ¿Cerrar igual?")) return;
  if (trabajo) trabajo.enCurso = false;
  await api("/api/salir", { method: "POST" }).catch(() => {});
  document.querySelector("main").replaceChildren(
    elemento("p", "zona-titulo", "La aplicación se cerró. Ya podés cerrar esta pestaña."),
  );
  $("salir").hidden = true;
});

// Mientras la página esté abierta, la aplicación no se cierra sola.
setInterval(() => fetch("/api/ping").catch(() => {}), 60_000);
verEstado().catch(() => {});

$("elegir-carpeta").addEventListener("click", elegirCarpeta);
$("elegir-archivos").addEventListener("click", () => $("entrada-archivos").click());
for (const id of ["entrada-carpeta", "entrada-archivos"]) {
  $(id).addEventListener("change", (e) => convertir(desdeSelector(e.target)));
}

const puedeSoltar = () => !$("inicio").hidden;
addEventListener("dragover", (e) => {
  e.preventDefault();
  e.dataTransfer.dropEffect = puedeSoltar() ? "copy" : "none";
  $("zona").classList.toggle("encima", puedeSoltar());
});
addEventListener("dragleave", (e) => {
  if (!e.relatedTarget) $("zona").classList.remove("encima");
});
addEventListener("drop", async (e) => {
  e.preventDefault();
  $("zona").classList.remove("encima");
  if (!puedeSoltar()) return;
  try {
    await convertir(await desdeArrastre(e.dataTransfer));
  } catch {
    avisar("No se pudo leer lo que arrastraste. Probá con el botón Elegir carpeta.");
  }
});

$("detener").addEventListener("click", () => {
  trabajo.detener = true;
  $("detener").disabled = true;
  actualizarResumen();
});
$("abrir").addEventListener("click", async () => {
  try {
    await api(`/api/trabajos/${trabajo.id}/abrir`, { method: "POST" });
  } catch (error) {
    avisar((await servidorVivo()) ? error.message : CERRADA);
  }
});
$("zip").addEventListener("click", () => {
  if (enVentana) guardarComo($("zip"), "");
  else location.href = `/api/trabajos/${trabajo.id}/zip`;
});
$("bajar").addEventListener("click", (e) => {
  if (!enVentana) return;
  e.preventDefault();
  guardarComo($("bajar"), `?archivo=${$("bajar").dataset.archivo}`);
});
$("nueva").addEventListener("click", () => {
  avisar("");
  cerrarVista();
  $("trabajo").hidden = true;
  $("inicio").hidden = false;
});
$("solo-problemas").addEventListener("change", (e) => {
  $("arbol").classList.toggle("solo-problemas", e.target.checked);
});
$("cerrar-vista").addEventListener("click", cerrarVista);

addEventListener("beforeunload", (e) => {
  if (trabajo?.enCurso) e.preventDefault();
});
