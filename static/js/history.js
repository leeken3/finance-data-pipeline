document.addEventListener('DOMContentLoaded',()=>{
  const bindBulkDelete=(selectors, confirmMessage)=>{
    const checks=[...document.querySelectorAll(selectors.checks)];
    const header=document.querySelector(selectors.header);
    const deleteButton=document.querySelector(selectors.button);
    const form=document.querySelector(selectors.form);
    if(!checks.length&&!header&&!deleteButton&&!form)return;
    function syncDeleteButton(){if(deleteButton)deleteButton.disabled=!checks.some(check=>check.checked)}
    checks.forEach(check=>check.addEventListener('change',()=>{
      syncDeleteButton();
      if(header)header.checked=checks.length>0&&checks.every(item=>item.checked);
    }));
    if(header)header.addEventListener('change',()=>{checks.forEach(check=>check.checked=header.checked);syncDeleteButton()});
    if(form)form.addEventListener('submit',event=>{if(!checks.some(check=>check.checked)||!confirm(confirmMessage))event.preventDefault()});
    syncDeleteButton();
  };
  bindBulkDelete(
    {checks:'.transaction-checkbox',header:'#header-check',button:'#delete-selected',form:'#history-delete-form'},
    'Delete the selected transactions?'
  );
  bindBulkDelete(
    {checks:'.category-check',header:'#category-header-check',button:'#category-delete-selected',form:'#category-delete-form'},
    'Delete the selected categories?'
  );
  const search=document.querySelector('.search-field input[type="search"]');
  if(search){
    search.addEventListener('search',()=>{if(search.value==='')search.form.submit()});
    search.addEventListener('input',()=>{if(search.value==='')search.form.submit()});
  }
});
