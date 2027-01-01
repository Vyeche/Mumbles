# What changed from Typist

Mumbles started from [OmiroAI/ulanzi-vibekey](https://github.com/OmiroAI/ulanzi-vibekey) version 0.2.0, commit `007fd4b`.

**Fixed**
- Characters without a key (é, —) made it press Enter, which could send a half-finished message. They are now swapped for plain ones or left out.
- The words you spoke were printed, and so ended up in the system log when run as a service.
- The device rule let every account on the computer read the keypad. Now it is only the person logged in.
- The mic key as it comes from the factory (Super+H) wasn't recognised, and it switched windows on COSMIC.
- The 24-byte header from `pw-record` was heard as sound.

**Added**
- ✗ takes back the last phrase, or cancels a recording.
- The knob moves the cursor and erases, by letters or words.
- A badge on every screen, with a sound meter and hints.
- An app menu entry, an icon in the top bar, and only one copy at a time.
- Tests.

**Added in 0.2.0**
- Byte, on the badge, in the top bar and in the new settings window.
- Smooth movement, colours, sound meters, celebrations, bedtime and soft sounds.
- A language setting, which makes it about twice as fast.
- Words go back to NineLives if you started talking there, and the knob erases whole words there.
- `mumbles --toggle`, start at login, a sponsor button, and counts that need a yes and stay on the computer.

**Added in 0.3.0**
- Two more outfits for Byte, and four more colours for the badge.
- Questions from AI agents, answered with the mic key, and lights on the key while one waits.
- The key can also light up after talking, while ✓, ✗ and the knob work on the words. Off until switched on.
- A low battery warning.
- The installer's rule also covers the virtual keyboard Mumbles types with, and the keypad's own keys.

**Added in 0.4.0**
- More outfits for Byte: a sun hat with bear ears, and a bear snow suit.

**Added in 0.5.0**
- A black bear suit for Byte, with a green or a red bow.
- A Halloween costume for Byte: a red hood with bear ears, a cape and an axe.
- A leather jacket, glasses and grey hair for Byte.

**Taken out in 0.5.1**
- The brown bear snow suit. If you had picked it, Byte wears the red scarf again.

**Fixed in 0.5.2**
- Unplugging the Vibe Key at just the wrong moment could stop Mumbles. If Mumbles isn't allowed to hold the keypad, it says so once and tries once a second.
- Trying on Byte's outfits takes a quarter of the memory it did.
- In the settings: the question about counting folds away smoothly, Outfit and Bedtime are grey while Byte is off, the counts follow along while you look at them, and with "Move around" off Byte no longer waves for ever.

**Fixed after 0.5.2**
- ✗ pressed while a phrase was still "Working on it…" erased the phrase before it when the new one typed nothing. Now the older phrase stays.
- A keypad that another program holds no longer makes a virtual keyboard come and go once a second.
- The badge fades in from the start also when its panel opens late, and Byte fades when "Stand on the badge" is switched while the badge shows.
- Damaged drawings for an outfit no longer stop Mumbles: Byte wears the red scarf then. A faint stray dot above one walking drawing is gone.
- A damaged note about the key's lights, or a language that is no language code, is ignored.
- A wrong kind of value in `config.toml`, such as `sample_rate = "abc"`, falls back to the usual one instead of losing every phrase.
- The small program that lets AI agents ask you a question is now built and tested with Blood 0.0.30.
- `install.sh` says what to install when there is no C compiler, instead of stopping with a page of errors.

**Different defaults:** speech is handled on this computer, on the processor, with the `large-v3-turbo` model.

**Left out:** the Windows and Mac packaging, the `.deb`, and the background service.
