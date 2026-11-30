# Simulador de Portafolios Evolve

Página estática (GitHub Pages) para comparar hasta tres portafolios:

1. **Constructor:** modelos base (Core, Custom, Todo Equities, 60/40 y otros ilustrativos) con pesos editables.
2. **Backtest** desde ago-2021, en USD o MXN, con rebalanceo mensual, trimestral, anual o sin rebalanceo. Incluye métricas (CAGR, volatilidad, Sharpe, Sortino, drawdown, VaR/CVaR, beta).
3. **Riesgo:** contribución de cada activo al riesgo, correlaciones y composición por bloque.
4. **Estrés:** episodios históricos (2022, yen 2024, aranceles 2025, IA 2026) y un choque hipotético de acciones, tasas y tipo de cambio.
5. **Monte Carlo:** bootstrap histórico o paramétrico, con aportaciones o retiros y probabilidad de alcanzar una meta.

## Datos

- `data/prices.json`: lo actualiza `scripts/update_data.py` (Yahoo Finance, cierre ajustado) dos veces por día hábil con GitHub Actions (`.github/workflows/update-data.yml`).
- **CAPVX** (el sitio oficial no admite descargas automatizadas):
  - Hasta dic-2025: NAV diario del repo Core-Custom-Portfolios (`data/seed_core_custom.json`; proxy PSP antes del 20-sep-2024).
  - 2026 en adelante: rendimientos mensuales oficiales del factsheet en `data/capvx_monthly_official.json` (agregar cada mes).
  - Después del último mes oficial: NAV diarios a mano en `data/capvx_nav_manual.json` (`{"AAAA-MM-DD": nav}`).
- **INFR → IGF:** Yahoo ya no publica INFR; se usa IGF (iShares Global Infrastructure) como proxy.
- La corrida falla (y no publica) si falta un ticker crítico; la página avisa si una serie lleva más de una semana sin precio.

## Correr localmente

```
python scripts/update_data.py      # descarga la historia completa (Yahoo reescala el adjclose con cada dividendo)
python -m http.server 8766         # abrir http://localhost:8766 (con doble clic en index.html no carga los datos)
```

Uso interno. Las simulaciones no son rendimientos oficiales de los fondos ni una garantía de resultados.

## Visión de mercado e Inversionistas (dic-2026)
- `mercado.html`: CMAs de largo plazo de 6 casas (consenso, rango, prima vs cash), objetivos 2027 de los bancos contra el
  mercado, preferencias OW/N/UW, scorecard y base de llamadas con fuente.
- `inversionistas.html`: fichas de Buffett/Abel, Marks, Dalio, Grantham y Ackman (fuentes primarias), posiciones 13F de 9
  inversionistas, coincidencias y matriz de principios.
- Monte Carlo del simulador: método "Paramétrico con CMAs de las casas".
- Datos: `data/conocimiento.json`, generado por Evolve Intel (`scripts/export_web.py`) a partir de `config/cmas.yaml`,
  `knowledge/research/house_views.csv`, `knowledge/inversionistas/` y la base de 13F. No lo actualiza GitHub Actions: se
  regenera cuando se corre el research semanal.
