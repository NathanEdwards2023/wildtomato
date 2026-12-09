// Payment modal and submission controls.
const paymentDialog = document.querySelector("#payment-dialog");

if (paymentDialog) {
    const paymentForm = document.querySelector("#payment-preview-form");
    const feedback = document.querySelector("#payment-feedback");
    const submitButton = paymentForm.querySelector('button[type="submit"]');
    const cancelButton = document.querySelector("#cancel-payment");
    let submitting = false;

    const openButton = document.querySelector("#open-payment");
    const emptyMessage = document.querySelector("#empty-order-message");

    openButton.addEventListener("click", () => {
        // An order with nothing on it cannot be paid for or closed.
        if (openButton.hasAttribute("data-empty-order")) {
            emptyMessage.hidden = false;
            return;
        }
        paymentForm.reset();
        feedback.textContent = "";
        paymentDialog.showModal();
    });

    cancelButton.addEventListener("click", () => {
        paymentDialog.close();
    });

    paymentForm.addEventListener("input", () => {
        feedback.textContent = "";
    });

    paymentForm.addEventListener("submit", event => {
        if (submitting || !paymentForm.reportValidity()) {
            event.preventDefault();
            return;
        }

        const tip = document.querySelector("#payment-tip").valueAsNumber;

        if (!Number.isFinite(tip) || tip < 0) {
            event.preventDefault();
            feedback.textContent = "Enter a valid tip amount.";
            return;
        }

        submitting = true;
        submitButton.disabled = true;
        cancelButton.disabled = true;
        feedback.textContent = "Recording payment...";
    });

    paymentDialog.addEventListener("cancel", event => {
        if (submitting) {
            event.preventDefault();
        }
    });
}
