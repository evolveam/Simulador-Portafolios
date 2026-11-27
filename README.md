# Simulador de Portafolios Evolve

Página estática (GitHub Pages) para comparar hasta tres portafolios:

1. **Constructor:** modelos base (Core, Custom, Todo Equities, 60/40 y otros ilustrativos) con pesos editables.
2. **Backtest** desde ago-2021, en USD o MXN, con rebalanceo mensual, trimestral, anual o sin rebalanceo. Incluye métricas (CAGR, volatilidad, Sharpe, Sortino, drawdown, VaR/CVaR, beta).
3. **Riesgo:** contribución de cada activo al riesgo, correlaciones y composición por bloque.
4. **Estrés:** episodios históricos (2022, yen 2024, aranceles 2025, IA 2026) y un choque hipotético de acciones, tasas y tipo de cambio.
5. **Monte Carlo:** bootstrap histórico o paramétrico, con aportaciones o retiros y probabilidad de alcanzar una meta.

## Datos

- `data/prices.json`: lo actualiza `scripts/update_data.py` (Yahoo Finance, cierre ajustado) dos veces por día hábil con GitHub Actions (`.github/workflows/update-data.yml`).
- **CAPVX:** serie empalmada del repo Core-Custom-Portfolios (`data/seed_core_custom.json`; proxy PSP antes del 20-sep-2024). Los NAV nuevos se capturan a mano en `data/capvx_nav_manual.json` con el formato `{"AAAA-MM-DD": nav}`, porque el sitio oficial no admite descargas automatizadas.

## Correr localmente

```
python scripts/update_data.py          # incremental
python scripts/update_data.py --full   # reconstruye desde 2021
python -m http.server 8766             # abrir http://localhost:8766
```

Uso interno. Las simulaciones no son rendimientos oficiales de los fondos ni una garantía de resultados.
