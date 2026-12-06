// GP557-34: submit the payment to Django; the database validates and stores it.
(() => {
    const dialog = document.querySelector("#payment-dialog");
    if (!dialog) return;
    const form = document.querySelector("#payment-form");
    const amount = document.querySelector("#payment-amount");
    document.querySelector("#open-payment").addEventListener("click", () => dialog.showModal());
    document.querySelector("#cancel-payment").addEventListener("click", () => dialog.close());
    form.querySelectorAll('[name="payment_method"]').forEach(input => {
        input.addEventListener("change", () => {
            amount.value = input.dataset.amount;
        });
    });
    form.addEventListener("submit", () => {
        const button = form.querySelector('[type="submit"]');
        button.disabled = true;
        button.textContent = "Recording payment…";
    });
})();
