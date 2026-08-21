const form = document.querySelector('#scan-form');
if (form) {
  const from = form.querySelector('[name="start_date"]');
  const to = form.querySelector('[name="end_date"]');
  document.querySelectorAll('[data-days]').forEach(button => {
    button.addEventListener('click', () => {
      const today = new Date();
      const end = new Date(today);
      end.setDate(today.getDate() + Number(button.dataset.days));
      const localDate = d => {
        const year = d.getFullYear();
        const month = String(d.getMonth() + 1).padStart(2, '0');
        const day = String(d.getDate()).padStart(2, '0');
        return `${year}-${month}-${day}`;
      };
      from.value = localDate(today);
      to.value = localDate(end);
    });
  });
}

const dailyForm = document.querySelector('#daily-form');
if (dailyForm) {
  const dateInput = dailyForm.querySelector('[name="scan_date"]');
  document.querySelectorAll('[data-daily-days]').forEach(button => {
    button.addEventListener('click', () => {
      const value = new Date();
      value.setDate(value.getDate() + Number(button.dataset.dailyDays));
      const year = value.getFullYear();
      const month = String(value.getMonth() + 1).padStart(2, '0');
      const day = String(value.getDate()).padStart(2, '0');
      dateInput.value = `${year}-${month}-${day}`;
      dailyForm.requestSubmit();
    });
  });
  dailyForm.addEventListener('submit', () => {
    const submit = dailyForm.querySelector('button[type="submit"]');
    if (submit) {
      submit.disabled = true;
      submit.querySelector('span').textContent = 'Calculating conjunctions…';
    }
  });
}

const copyButton = document.querySelector('#copy-tickers');
if (copyButton) {
  copyButton.addEventListener('click', async () => {
    const tickers = copyButton.dataset.tickers || '';
    const status = document.querySelector('#copy-status');
    try {
      await navigator.clipboard.writeText(tickers);
      const count = tickers ? tickers.split(',').length : 0;
      copyButton.textContent = `Copied ${count} tickers`;
      if (status) status.textContent = 'Paste these tickers into Finviz or another screener.';
    } catch (error) {
      if (status) status.textContent = `Copy this list: ${tickers}`;
    }
  });
}
