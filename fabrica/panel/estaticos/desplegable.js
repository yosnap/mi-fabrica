/*
  Desplegable propio: mejora cada <select data-desplegable> sin quitarlo del formulario.
  El <select> sigue siendo la fuente del valor (se envía con el form y funciona sin JS); aquí solo se
  oculta y se le pone delante un botón disparador con una lista (role="listbox"). Al elegir se actualiza
  el select y se lanza su evento «change», así que cualquier lógica que dependa de él sigue funcionando.
*/
(function () {
  "use strict";
  var contador = 0;

  function mejorar(select) {
    if (select.dataset.mejorado) return;
    select.dataset.mejorado = "1";
    contador += 1;
    var id = "desplegable-" + contador;
    var opciones = Array.prototype.slice.call(select.options);
    var activa = -1;
    var buffer = "";
    var temporizador = null;

    var raiz = document.createElement("div");
    raiz.className = "desplegable";
    var boton = document.createElement("button");
    boton.type = "button";
    boton.className = "desplegable-boton";
    boton.setAttribute("aria-haspopup", "listbox");
    boton.setAttribute("aria-expanded", "false");
    boton.setAttribute("aria-controls", id + "-lista");
    var etiquetas = select.labels || [];
    var etiquetaIds = Array.prototype.map.call(etiquetas, function (l) {
      if (!l.id) l.id = id + "-etiqueta";
      return l.id;
    });
    var texto = document.createElement("span");
    texto.className = "desplegable-texto";
    texto.id = id + "-texto";
    var flecha = document.createElement("span");
    flecha.className = "desplegable-flecha";
    flecha.setAttribute("aria-hidden", "true");
    boton.appendChild(texto);
    boton.appendChild(flecha);
    boton.setAttribute("aria-labelledby", etiquetaIds.concat(texto.id).join(" "));

    var lista = document.createElement("ul");
    lista.className = "desplegable-lista";
    lista.id = id + "-lista";
    lista.setAttribute("role", "listbox");
    lista.tabIndex = -1;
    lista.hidden = true;
    if (etiquetaIds.length) lista.setAttribute("aria-labelledby", etiquetaIds.join(" "));
    var items = opciones.map(function (op, i) {
      var li = document.createElement("li");
      li.id = id + "-op-" + i;
      li.className = "desplegable-opcion";
      li.setAttribute("role", "option");
      li.textContent = op.textContent;
      if (op.disabled) li.setAttribute("aria-disabled", "true");
      li.addEventListener("mousedown", function (e) { e.preventDefault(); });
      li.addEventListener("click", function () { if (!op.disabled) elegir(i); });
      lista.appendChild(li);
      return li;
    });

    select.classList.add("desplegable-original");
    select.tabIndex = -1;
    select.setAttribute("aria-hidden", "true");
    select.parentNode.insertBefore(raiz, select);
    raiz.appendChild(select);
    raiz.appendChild(boton);
    raiz.appendChild(lista);

    function pintar() {
      var sel = select.selectedIndex;
      texto.textContent = sel >= 0 ? opciones[sel].textContent : "";
      items.forEach(function (li, i) { li.setAttribute("aria-selected", i === sel ? "true" : "false"); });
    }
    function marcar(i) {
      if (activa >= 0 && items[activa]) items[activa].classList.remove("activa");
      activa = i;
      if (i >= 0) {
        items[i].classList.add("activa");
        lista.setAttribute("aria-activedescendant", items[i].id);
        items[i].scrollIntoView({ block: "nearest" });
      } else {
        lista.removeAttribute("aria-activedescendant");
      }
    }
    function abierto() { return !lista.hidden; }
    function abrir() {
      if (select.disabled) return;
      lista.hidden = false;
      boton.setAttribute("aria-expanded", "true");
      marcar(select.selectedIndex >= 0 ? select.selectedIndex : siguiente(-1, 1));
      lista.focus();
    }
    function cerrar(devolverFoco) {
      lista.hidden = true;
      boton.setAttribute("aria-expanded", "false");
      marcar(-1);
      if (devolverFoco) boton.focus();
    }
    function elegir(i) {
      if (select.selectedIndex !== i) {
        select.selectedIndex = i;
        select.dispatchEvent(new Event("input", { bubbles: true }));
        select.dispatchEvent(new Event("change", { bubbles: true }));
      }
      pintar();
      cerrar(true);
    }
    function siguiente(desde, paso) {
      var i = desde + paso;
      while (i >= 0 && i < opciones.length) {
        if (!opciones[i].disabled) return i;
        i += paso;
      }
      return desde;
    }
    function saltarPorTexto(letra) {
      buffer += letra.toLowerCase();
      clearTimeout(temporizador);
      temporizador = setTimeout(function () { buffer = ""; }, 700);
      var base = buffer.length === 1 ? activa + 1 : activa;
      for (var k = 0; k < opciones.length; k++) {
        var i = (base + k + opciones.length) % opciones.length;
        if (!opciones[i].disabled && opciones[i].textContent.trim().toLowerCase().indexOf(buffer) === 0) {
          marcar(i);
          return;
        }
      }
    }

    boton.addEventListener("click", function () { abierto() ? cerrar(true) : abrir(); });
    boton.addEventListener("keydown", function (e) {
      if (["ArrowDown", "ArrowUp", "Enter", " "].indexOf(e.key) >= 0) {
        e.preventDefault();
        abrir();
      }
    });
    lista.addEventListener("keydown", function (e) {
      var k = e.key;
      if (k === "ArrowDown") { e.preventDefault(); marcar(siguiente(activa, 1)); }
      else if (k === "ArrowUp") { e.preventDefault(); marcar(siguiente(activa, -1)); }
      else if (k === "Home") { e.preventDefault(); marcar(siguiente(-1, 1)); }
      else if (k === "End") { e.preventDefault(); marcar(siguiente(opciones.length, -1)); }
      else if (k === "Enter" || k === " ") { e.preventDefault(); if (activa >= 0) elegir(activa); }
      else if (k === "Escape") { e.preventDefault(); cerrar(true); }
      else if (k === "Tab") { cerrar(false); }
      else if (k.length === 1 && !e.ctrlKey && !e.metaKey && !e.altKey) { e.preventDefault(); saltarPorTexto(k); }
    });
    lista.addEventListener("blur", function () { if (abierto()) cerrar(false); });
    document.addEventListener("mousedown", function (e) {
      if (abierto() && !raiz.contains(e.target)) cerrar(false);
    });
    select.addEventListener("change", pintar);
    if (select.form) select.form.addEventListener("reset", function () { setTimeout(pintar, 0); });
    pintar();
  }

  function iniciar() {
    Array.prototype.forEach.call(document.querySelectorAll("select[data-desplegable]"), mejorar);
  }
  if (document.readyState === "loading") document.addEventListener("DOMContentLoaded", iniciar);
  else iniciar();
})();
