document.addEventListener('DOMContentLoaded',()=>{
  document.querySelectorAll('.track i[data-width]').forEach(bar=>{bar.style.width=`${bar.dataset.width}%`});
  document.querySelectorAll('.column[data-height]').forEach(column=>{column.style.height=`${column.dataset.height}px`; column.parentElement.style.setProperty('--bar-height',`${column.dataset.height}px`)});
  const updateBudgetTable=(target)=>{
    document.querySelectorAll('.budget-table').forEach(table=>{
      table.dataset.targetCents=String(target);
      table.querySelectorAll('.budget-row').forEach(row=>{
        const difference=Number(row.dataset.amountCents)-target;
        const status=difference>0?'Over target':difference<0?'Under target':'At target';
        const state=difference>0?'over':difference<0?'under':'at';
        row.classList.remove('over','under','at');
        row.classList.add(state);
        row.querySelector('.budget-status').textContent=status;
        row.querySelector('.budget-amount').textContent=`$${(Math.abs(difference)/100).toLocaleString('en-CA',{minimumFractionDigits:2,maximumFractionDigits:2})}`;
      });
    });
  };
  const targetLine=document.querySelector('.target-line');
  if(targetLine){
    const plotHeight=220;
    const bottomPadding=28;
    const scale=Number(targetLine.dataset.scale);
    let dragging=false;
    const formatMoney=(cents)=>`$${(Math.abs(cents)/100).toLocaleString('en-CA',{minimumFractionDigits:2,maximumFractionDigits:2})}`;
    const updateBarTooltips=(target)=>{
      targetLine.parentElement.querySelectorAll('.column[data-amount-cents]').forEach(bar=>{
        const amount=Number(bar.dataset.amountCents);
        const difference=amount-target;
        const wording=difference>0?'over':difference<0?'under':'at';
        bar.dataset.tooltip=`(${formatMoney(difference)} ${wording} target)`;
        bar.classList.toggle('over-target',difference>0);
        bar.classList.toggle('under-target',difference<0);
      });
    };
    const setTarget=(event)=>{
      const chart=targetLine.parentElement.getBoundingClientRect();
      const plotBottom=chart.bottom-bottomPadding;
      const raw=Math.max(0,Math.round(((plotBottom-event.clientY)/plotHeight*scale)/10000)*10000);
      targetLine.dataset.targetCents=String(raw);
      targetLine.style.bottom=`${bottomPadding+(raw/scale*plotHeight)}px`;
      targetLine.querySelector('span').textContent=`Target Expense: $${(raw/100).toLocaleString('en-CA',{minimumFractionDigits:2,maximumFractionDigits:2})}`;
      updateBarTooltips(raw);
      updateBudgetTable(raw);
      return raw;
    };
    updateBarTooltips(Number(targetLine.dataset.targetCents));
    updateBudgetTable(Number(targetLine.dataset.targetCents));
    targetLine.addEventListener('pointerdown',event=>{
      dragging=true; targetLine.classList.add('is-dragging'); targetLine.setPointerCapture(event.pointerId); setTarget(event); event.preventDefault();
    });
    targetLine.addEventListener('pointermove',event=>{if(dragging)setTarget(event)});
    targetLine.addEventListener('pointerup',event=>{
      if(!dragging)return;
      dragging=false; targetLine.classList.remove('is-dragging');
      const value=Number(targetLine.dataset.targetCents);
      const url=new URL(window.location.href); url.searchParams.set('target',(value/100).toFixed(2)); window.history.replaceState({},'',url);
      fetch('/target-expense',{method:'POST',headers:{'Content-Type':'application/x-www-form-urlencoded'},body:`target=${encodeURIComponent((value/100).toFixed(2))}`,keepalive:true});
    });
  }
  const tooltip=document.createElement('div');
  tooltip.className='pie-tooltip';
  document.body.appendChild(tooltip);
  document.querySelectorAll('[data-tooltip]').forEach(slice=>{
    const show=(event)=>{
      tooltip.textContent=slice.dataset.tooltip;
      tooltip.classList.add('visible');
      if(event) { tooltip.style.left=`${event.clientX+14}px`; tooltip.style.top=`${event.clientY+14}px`; }
    };
    slice.addEventListener('mouseenter',show);
    slice.addEventListener('mousemove',show);
    slice.addEventListener('focus',()=>show());
    slice.addEventListener('click',()=>tooltip.classList.toggle('visible'));
    slice.addEventListener('mouseleave',()=>tooltip.classList.remove('visible'));
    slice.addEventListener('blur',()=>tooltip.classList.remove('visible'));
  });
  const yearToggle=document.querySelector('#year-toggle');
  const yearMenu=document.querySelector('#year-menu');
  if(yearToggle&&yearMenu){
    yearToggle.addEventListener('click',()=>yearMenu.classList.toggle('open'));
    document.addEventListener('click',event=>{if(!event.target.closest('.year-picker'))yearMenu.classList.remove('open')});
  }
  const reportPeriod=document.querySelector('#report-period');
  const reportDates=document.querySelector('#report-custom-dates');
  if(reportPeriod&&reportDates){
    const updateReportDates=()=>{reportDates.style.display=reportPeriod.value==='custom'?'grid':'none'};
    reportPeriod.addEventListener('change',updateReportDates); updateReportDates();
  }
  const reportForm=document.querySelector('#report-pdf-form');
  if(reportForm){
    let saveTimer;
    const saveReportDraft=()=>{
      clearTimeout(saveTimer);
      saveTimer=setTimeout(()=>{
        const data=new URLSearchParams(new FormData(reportForm));
        data.set('period',reportPeriod ? reportPeriod.value : data.get('period'));
        fetch('/reports/preview',{method:'POST',body:data,keepalive:true});
      },120);
    };
    reportForm.querySelectorAll('input[type=checkbox]').forEach(input=>input.addEventListener('change',saveReportDraft));
    reportForm.addEventListener('submit',()=>saveReportDraft());
  }
});
