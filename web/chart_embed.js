'use strict';
(() => {
  const INDEX_TV = {
    VNINDEX: 'HOSE:VNINDEX',
    VN30: 'HOSE:VN30',
    VN100: 'HOSE:VN100',
    HNXINDEX: 'HNX:HNXINDEX',
    HNX30: 'HNX:HNX30',
    HNXUPCOMINDEX: 'UPCOM:UPCOMINDEX',
  };
  const BOARD_MAP = { HOSE: 'HOSE', HSX: 'HOSE', HNX: 'HNX', UPCOM: 'UPCOM' };

  function tvSymbol(ticker, exchange) {
    const code = String(ticker || '').trim().toUpperCase();
    if (!/^[A-Z0-9-]{1,24}$/.test(code)) return null;
    if (INDEX_TV[code]) return INDEX_TV[code];
    const rawBoard = String(exchange || '').replace(/^Board\./i, '').trim().toUpperCase();
    const board = BOARD_MAP[rawBoard] || 'HOSE';
    return `${board}:${code}`;
  }

  window.X10ChartEmbed = {
    url(ticker, exchange) {
      const code = String(ticker || '').trim().toUpperCase();
      const rawBoard = String(exchange || '').replace(/^Board\./i, '').trim().toUpperCase();
      const board = BOARD_MAP[rawBoard];
      if (!/^[A-Z0-9-]{1,24}$/.test(code) || !board) return null;
      return `https://www.tradingview.com/symbols/${board}-${code}/`;
    },
    chartUrl(ticker, exchange) {
      const sym = tvSymbol(ticker, exchange);
      return sym ? `https://www.tradingview.com/chart/?symbol=${encodeURIComponent(sym)}` : null;
    },
    symbol: tvSymbol,
  };
})();
