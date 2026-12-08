/** "Who can upload" control of the Transfers settings block (SDD-003): two options, the PC's choice is remembered. */
export const POLICY_LABELS = {
	pc_only: "Only this PC",
	anyone_with_qr: "This PC and anyone with the QR",
};
export const POLICY_HINTS = {
	pc_only: "Phones can download but not upload.",
	anyone_with_qr: "Phones can add files and messages too.",
};
const POLICIES = ["pc_only", "anyone_with_qr"];
let current;
function container() {
	return document.getElementById("transfer-upload-policy");
}
/** Whether `mountUploadPolicy` already built the control. */
export function isUploadPolicyMounted() {
	return !!container()?.querySelector(".transfer-policy-option");
}
/** Build the control inside `#transfer-upload-policy`. `post` is injectable for tests. */
export function mountUploadPolicy(post) {
	const root = container();
	if (!root) {
		return;
	}
	root.replaceChildren();
	const label = document.createElement("span");
	label.className = "transfer-policy-label";
	label.id = "transfer-upload-policy-label";
	label.textContent = "Who can upload";
	const group = document.createElement("div");
	group.className = "transfer-policy-options";
	group.setAttribute("role", "group");
	group.setAttribute("aria-labelledby", label.id);
	for (const policy of POLICIES) {
		const button = document.createElement("button");
		button.type = "button";
		button.className = "transfer-policy-option";
		button.dataset["policy"] = policy;
		button.setAttribute("aria-pressed", "false");
		button.textContent = POLICY_LABELS[policy];
		button.addEventListener("click", () => {
			if (current === policy) {
				return;
			}
			void post(policy);
		});
		group.appendChild(button);
	}
	const hint = document.createElement("span");
	hint.className = "hint transfer-policy-hint";
	root.append(label, group, hint);
	updateUploadPolicy(current);
}
/** Reflect the snapshot's `transfer_upload_policy` (undefined: nothing pressed, no hint). */
export function updateUploadPolicy(policy) {
	current = policy;
	const root = container();
	if (!root) {
		return;
	}
	for (const button of root.querySelectorAll(".transfer-policy-option")) {
		button.setAttribute("aria-pressed", String(button.dataset["policy"] === policy));
	}
	const hint = root.querySelector(".transfer-policy-hint");
	if (hint) {
		hint.textContent = policy ? POLICY_HINTS[policy] : "";
	}
}
