document.addEventListener("DOMContentLoaded", () => {
    const previewObjectUrls = new WeakMap();

    const clearAttachmentPreviews = (form) => {
        const preview = form.querySelector("[data-attachment-previews]");
        if (!preview) {
            return;
        }
        (previewObjectUrls.get(form) || []).forEach((url) => URL.revokeObjectURL(url));
        previewObjectUrls.delete(form);
        preview.replaceChildren();
        preview.hidden = true;
    };

    document.querySelectorAll('input[type="file"][name="media_files"]').forEach((input) => {
        const form = input.closest("form");
        const preview = form.querySelector("[data-attachment-previews]");

        input.addEventListener("change", () => {
            clearAttachmentPreviews(form);
            const files = Array.from(input.files || []);
            if (!files.length) {
                return;
            }

            preview.hidden = false;
            const objectUrls = [];
            files.forEach((file) => {
                const card = document.createElement("figure");
                card.className = "attachment-preview";
                const extension = file.name.split(".").pop().toLowerCase();
                const isImage = file.type.startsWith("image/") || ["jpg", "jpeg", "png", "webp"].includes(extension);
                const isVideo = file.type.startsWith("video/") || ["mp4", "webm"].includes(extension);

                if (isImage || isVideo) {
                    const media = document.createElement(isImage ? "img" : "video");
                    const objectUrl = URL.createObjectURL(file);
                    objectUrls.push(objectUrl);
                    media.src = objectUrl;
                    if (isImage) {
                        media.alt = file.name;
                    } else {
                        media.controls = true;
                        media.preload = "metadata";
                    }
                    card.append(media);
                }

                const caption = document.createElement("figcaption");
                caption.textContent = `${file.name} · ${(file.size / (1024 * 1024)).toFixed(1)} MB`;
                card.append(caption);
                preview.append(card);
            });
            previewObjectUrls.set(form, objectUrls);
        });
    });

    const initializeReactionControls = (root) => {
        const controls = [];
        if (root.matches && root.matches("[data-reaction-control]")) {
            controls.push(root);
        }
        controls.push(...root.querySelectorAll("[data-reaction-control]"));
        controls.forEach((control) => {
            if (control.dataset.reactionReady === "true") {
                return;
            }
            control.dataset.reactionReady = "true";
            const picker = control.querySelector("[data-reaction-picker]");
            const openButton = control.querySelector("[data-reaction-open]");
            let hoverTimer;

            const setOpen = (open) => {
                picker.hidden = !open;
                openButton.setAttribute("aria-expanded", String(open));
                control.classList.toggle("is-open", open);
            };

            control.addEventListener("mouseenter", () => {
                hoverTimer = window.setTimeout(() => setOpen(true), 550);
            });
            control.addEventListener("mouseleave", () => {
                window.clearTimeout(hoverTimer);
                if (!control.contains(document.activeElement)) {
                    setOpen(false);
                }
            });
            control.addEventListener("focusin", () => setOpen(true));
            control.addEventListener("focusout", (event) => {
                if (!control.contains(event.relatedTarget)) {
                    setOpen(false);
                }
            });
            openButton.addEventListener("click", () => setOpen(true));
            control.addEventListener("keydown", (event) => {
                if (event.key === "Escape" && !picker.hidden) {
                    setOpen(false);
                    openButton.focus();
                }
            });

            control.querySelectorAll("form").forEach((form) => {
                form.addEventListener("submit", async (event) => {
                    if (!window.fetch || control.dataset.submitting === "true") {
                        if (control.dataset.submitting === "true") {
                            event.preventDefault();
                        }
                        return;
                    }

                    event.preventDefault();
                    control.dataset.submitting = "true";
                    control.setAttribute("aria-busy", "true");
                    const submitButtons = Array.from(control.querySelectorAll('button[type="submit"]'));
                    submitButtons.forEach((button) => {
                        button.disabled = true;
                    });
                    const status = control.querySelector("[data-reaction-status]");
                    const formData = new FormData(form);
                    if (event.submitter && event.submitter.name) {
                        formData.set(event.submitter.name, event.submitter.value);
                    }

                    try {
                        const response = await window.fetch(form.action, {
                            method: form.method || "POST",
                            body: formData,
                            credentials: "same-origin",
                            headers: {
                                Accept: "application/json",
                                "X-Requested-With": "XMLHttpRequest",
                            },
                        });
                        const contentType = response.headers.get("content-type") || "";
                        if (!response.ok || !contentType.includes("application/json")) {
                            throw new Error("The reaction request failed.");
                        }

                        const result = await response.json();
                        const mainButton = control.querySelector("[data-reaction-main]");
                        const selectedReaction = result.reaction || "like";
                        const selectedLabel = result.reaction
                            ? `${result.reaction_emoji} ${result.reaction_label}`
                            : "👍 Like";

                        mainButton.value = selectedReaction;
                        mainButton.querySelector("[data-reaction-label]").textContent = selectedLabel;
                        mainButton.querySelector("[data-reaction-count]").textContent = result.count;
                        mainButton.classList.toggle("is-liked", Boolean(result.reaction));
                        mainButton.setAttribute(
                            "aria-label",
                            result.reaction ? "Change or remove your reaction" : "Like",
                        );
                        control.querySelectorAll("[data-reaction-option]").forEach((button) => {
                            button.setAttribute("aria-pressed", String(button.value === result.reaction));
                        });
                        status.textContent = result.reaction
                            ? `Reacted ${result.reaction_label}.`
                            : "Reaction removed.";
                        status.classList.add("visually-hidden");
                        status.classList.remove("reaction-feedback-error");
                    } catch (error) {
                        status.textContent = "Could not save your reaction. Please try again.";
                        status.classList.remove("visually-hidden");
                        status.classList.add("reaction-feedback-error");
                    } finally {
                        control.dataset.submitting = "false";
                        control.removeAttribute("aria-busy");
                        submitButtons.forEach((button) => {
                            button.disabled = false;
                        });
                    }
                });
            });
        });
    };

    initializeReactionControls(document);

    document.addEventListener("click", (event) => {
        const replyToggle = event.target.closest("[data-reply-toggle]");
        if (replyToggle) {
            const form = document.getElementById(`reply-form-${replyToggle.dataset.replyToggle}`);
            if (form) {
                form.hidden = !form.hidden;
                replyToggle.setAttribute("aria-expanded", String(!form.hidden));
                if (!form.hidden) {
                    form.querySelector("textarea").focus();
                }
            }
        }

        const emojiToggle = event.target.closest("[data-emoji-toggle]");
        if (emojiToggle) {
            const picker = emojiToggle.parentElement.querySelector("[data-emoji-picker]");
            picker.hidden = !picker.hidden;
            emojiToggle.setAttribute("aria-expanded", String(!picker.hidden));
        }

        const emojiButton = event.target.closest("[data-insert-emoji]");
        if (emojiButton) {
            const composer = emojiButton.closest("[data-emoji-composer]");
            const textarea = composer.closest("form").querySelector("[data-emoji-target]");
            const start = textarea.selectionStart;
            const end = textarea.selectionEnd;
            textarea.setRangeText(emojiButton.dataset.insertEmoji, start, end, "end");
            textarea.focus();
            composer.querySelector("[data-emoji-picker]").hidden = true;
            composer.querySelector("[data-emoji-toggle]").setAttribute("aria-expanded", "false");
        }

        document.querySelectorAll("[data-emoji-composer]").forEach((composer) => {
            if (!composer.contains(event.target)) {
                composer.querySelector("[data-emoji-picker]").hidden = true;
                composer.querySelector("[data-emoji-toggle]").setAttribute("aria-expanded", "false");
            }
        });

        document.querySelectorAll("[data-reaction-control]").forEach((control) => {
            if (!control.contains(event.target)) {
                control.querySelector("[data-reaction-picker]").hidden = true;
                control.querySelector("[data-reaction-open]").setAttribute("aria-expanded", "false");
                control.classList.remove("is-open");
            }
        });
    });

    document.addEventListener("submit", async (event) => {
        const form = event.target.closest("[data-async-form]");
        if (!form || !window.fetch) {
            return;
        }
        event.preventDefault();
        if (form.dataset.submitting === "true") {
            return;
        }

        form.dataset.submitting = "true";
        form.setAttribute("aria-busy", "true");
        const submitButtons = Array.from(form.querySelectorAll('button[type="submit"]'));
        submitButtons.forEach((button) => {
            button.disabled = true;
        });
        const status = form.querySelector("[data-async-status]");
        const showStatus = (message, isError) => {
            status.textContent = message;
            status.hidden = false;
            status.classList.toggle("form-feedback-error", isError);
            status.classList.toggle("visually-hidden", !isError);
        };
        const formData = new FormData(form);
        if (event.submitter && event.submitter.name) {
            formData.set(event.submitter.name, event.submitter.value);
        }

        try {
            const response = await window.fetch(form.action, {
                method: form.method || "POST",
                body: formData,
                credentials: "same-origin",
                headers: {
                    Accept: "application/json",
                    "X-Requested-With": "XMLHttpRequest",
                },
            });
            const contentType = response.headers.get("content-type") || "";
            if (!contentType.includes("application/json")) {
                throw new Error("Could not submit. Please refresh the page and try again.");
            }
            const result = await response.json();
            if (!response.ok) {
                throw new Error(result.error || "Could not submit. Please check the form and try again.");
            }

            const fragmentTemplate = document.createElement("template");
            fragmentTemplate.innerHTML = result.html;
            const insertedElement = fragmentTemplate.content.firstElementChild;
            if (!insertedElement) {
                throw new Error("The server returned an invalid response. Please try again.");
            }

            if (form.dataset.asyncForm === "post") {
                const postList = document.querySelector("[data-post-list]");
                const emptyState = postList.querySelector(".empty-state");
                if (emptyState) {
                    emptyState.remove();
                }
                const firstUnpinnedPost = postList.querySelector(".post-card:not(.pinned-post)");
                if (firstUnpinnedPost) {
                    postList.insertBefore(insertedElement, firstUnpinnedPost);
                } else {
                    postList.append(insertedElement);
                }
                form.reset();
                clearAttachmentPreviews(form);
                showStatus(result.message, false);
            } else {
                const postCard = form.closest(".post-card");
                const commentList = postCard.querySelector(".comment-list");
                const emptyComments = commentList.querySelector(".no-comments");
                if (emptyComments) {
                    emptyComments.remove();
                }

                if (result.kind === "reply") {
                    const repliesList = Array.from(commentList.querySelectorAll("[data-replies-for]"))
                        .find((element) => element.dataset.repliesFor === String(result.parent_id));
                    if (!repliesList) {
                        throw new Error("Could not find the comment for this reply. Please refresh and try again.");
                    }
                    repliesList.append(insertedElement);
                    const replyToggle = postCard.querySelector(`[data-reply-toggle="${result.parent_id}"]`);
                    if (replyToggle) {
                        replyToggle.setAttribute("aria-expanded", "true");
                    }
                } else {
                    commentList.append(insertedElement);
                }

                const commentCount = postCard.querySelector("[data-comment-count]");
                const nextCount = Number(commentCount.dataset.commentCount) + 1;
                commentCount.dataset.commentCount = String(nextCount);
                commentCount.textContent = `${nextCount} comment${nextCount === 1 ? "" : "s"}`;
                form.reset();
                showStatus(result.message, false);
            }

            initializeReactionControls(insertedElement);
            form.querySelectorAll("[data-emoji-picker]").forEach((picker) => {
                picker.hidden = true;
            });
            form.querySelectorAll("[data-emoji-toggle]").forEach((toggle) => {
                toggle.setAttribute("aria-expanded", "false");
            });
        } catch (error) {
            showStatus(error.message || "Could not submit. Please try again.", true);
        } finally {
            form.dataset.submitting = "false";
            form.removeAttribute("aria-busy");
            submitButtons.forEach((button) => {
                button.disabled = false;
            });
        }
    });
});
