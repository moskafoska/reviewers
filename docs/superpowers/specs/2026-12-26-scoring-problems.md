# 40 problems to mark

Invented problems, with no code. After each `Answer:` write **fix**, **investigate** or **note**, by
your own judgement and before reading the test results in the design. Take each statement as given.

1. A hospital's medication system. A change to the dosing screen. Under two simultaneous edits by different nurses, which happens a few times a month, the later save overwrites the earlier one with no message. A test reproduces it.

   Answer:

2. A payment service. A change to its logging. If a card is declined while debug mode is on, and debug mode was left on after a support call, the customer's access token is written to a log that outside contractors can read. Traced line by line in the code.

   Answer:

3. A personal photo site. A change adds a page-turn animation for decoration. The animation flickers on every page turn. Seen on screen.

   Answer:

4. A personal photo site. A change adds a page-turn animation for decoration. When the animation runs, the upload in progress is cancelled and the original photo, already removed from the phone, is lost. Happens whenever someone turns a page during an upload. Reproduced.

   Answer:

5. An online shop. A change to checkout. The pay button does nothing on one widely used browser. Reproduced; customers see it immediately.

   Answer:

6. An online shop. A change to checkout. A reviewer thinks two payments might be taken if the network drops at the wrong moment, but found no path in the code that sends the payment twice.

   Answer:

7. An online shop. A change adds a confetti effect after an order. On old phones the confetti does not appear. Reproduced; nothing else is affected.

   Answer:

8. An accounting tool. A change to the yearly tax export. Amounts in one rarely used currency are rounded wrongly, by a cent. Nobody is told. The export can be run again. A test shows it.

   Answer:

9. An accounting tool. A change to the yearly tax export. Every export leaves out the last day of the year, with no warning. The export can be run again once noticed. A test shows it.

   Answer:

10. A nuclear plant's visitor site. A change to the bike-shed booking page. The page shows the wrong colour for a full shed. Seen on screen.

   Answer:

11. A nuclear plant's cooling control. A change to the valve controller. A reviewer suspects the valve could stay shut if a sensor and its backup fail in the same second, and could not confirm how the code handles it.

   Answer:

12. A company chat tool. A change to message search. Search returns no result for words with accents, and says "no results". Users in several countries type these daily. Reproduced.

   Answer:

13. A company chat tool. A change adds custom emoji. Uploading a specially made image as an emoji lets any member read other members' private messages. Demonstrated with a working file.

   Answer:

14. A backup tool. A change to the restore command. When the disk is full, restore reports success but writes empty files over good ones. The disk is full now and then in normal use. Reproduced.

   Answer:

15. A backup tool. A change to the restore command. The help text spells "restore" wrongly. Seen in the text.

   Answer:

16. A code-review tool. A change to how it merges reports. If a reviewer formats a problem in an unexpected way, that problem is dropped from the merged list with no message. It has happened in a few of the past reviews. Reproduced.

   Answer:

17. A code-review tool. A change to how it merges reports. A helper function is written twice in two files with the same result. Nobody using the tool can tell. Read in the code.

   Answer:

18. A weather app. A change to the storm-alert feature. Alerts are sent ten minutes late when many users share a city, which is every storm. Users do not know the alert was late. Measured.

   Answer:

19. A weather app. A change adds a choice of icon themes. Picking a theme crashes the app every time; it opens normally again afterwards. Reproduced.

   Answer:

20. A school grading system. A change to the grade import. A reviewer says that a file with duplicate student numbers might mix up two students' grades, but did not find out whether duplicates are rejected earlier.

   Answer:

21. A school grading system. A change to the grade import. An import of 5,000 students takes nine seconds instead of three. It is run once a term. Measured.

   Answer:

22. A home-lighting app. A change to the sunset schedule. On the two days a year the clocks change, lights come on an hour late. The owner sees it that evening. Reproduced.

   Answer:

23. A password manager. A change to its settings page. If the user exports the vault, cancels halfway, and the computer crashes in the same second, an unencrypted copy of all passwords stays in a temporary folder. Traced in the code.

   Answer:

24. A password manager. A change to its settings page. A reviewer feels the settings page could be confusing, and names no setting or mistake.

   Answer:

25. A drone's flight software. A change to the landing routine. A reviewer suspects the motors could stop in mid-air if the battery reading and the height reading fail together, and could not confirm how the code handles it.

   Answer:

26. A cloud storage service. A change to shared links. A link that was withdrawn keeps working for anyone who has it, for good. Reproduced.

   Answer:

27. A mail program. A change to its spam filter. Once in a few hundred messages, a real message goes to the spam folder with no notice. Measured.

   Answer:

28. A mail program. A change adds birthday greetings in the sidebar. The greeting never appears, for anyone. Reproduced; nothing else is affected.

   Answer:

29. A deployment tool. A change to its settings loader. If a secret contains a line break and the first connection fails, the secret is printed in a build log only the same team can read. Traced in the code.

   Answer:

30. A calendar app. A change to repeating events. Deleting one event of a series deletes the whole series, every time, and there is no undo. Reproduced.

   Answer:

31. A calendar app. A change to repeating events. A reviewer thinks events might land on the wrong day across time zones, but did not check how the time zone is stored.

   Answer:

32. A drawing program. A change to its launch screen. The logo is two pixels off centre. Seen on screen.

   Answer:

33. A bank's internal phone book. A change to its sorting. Names starting with "Å" are listed last instead of first. Seen on screen.

   Answer:

34. A bank's transfer service. A change to the confirmation message. The message shows the wrong amount, while the right amount is sent, on every transfer. Reproduced.

   Answer:

35. A medical image viewer. A change to its zoom. At the largest zoom the ruler shows lengths 10% too short, with no sign that they are wrong. Doctors use that zoom now and then. Measured.

   Answer:

36. A game. A change to its daily leaderboard. A reviewer thinks a player could enter a false score by editing a request, but did not check whether the server verifies scores.

   Answer:

37. A build tool. A change to its cache. The cache is never emptied, and fills the disk after about a year of daily use; the build then stops with a clear message. Traced in the code.

   Answer:

38. A library's code. A change to a comment. The comment names a function that was renamed last year. Read in the code.

   Answer:

39. A news site. A change to its cookie banner. On phones the banner covers the page and cannot be closed, so nobody can read an article. Reproduced.

   Answer:

40. A tax office's upload page. A change to its progress bar. The bar reaches 100% a few seconds before the upload finishes; people who close the page then lose the upload without being told, a few each day. They can upload again. Measured.

   Answer:
