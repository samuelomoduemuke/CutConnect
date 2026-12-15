// How the Google sign-in process works:
/**
 * Someone presses Sign In with Google.
 * A Google window opens, and they pick an account.
 * Google provides a token.
 * The page sends the token to the Flask server (with a CSRF token for security).
 * Flask checks the token and creates a session cookie.
 * If sign in succeeds, the user is redirected to the home page (or the hair profile page if they're new).
 * If sign in fails, an error message is displayed.
 */

import { initializeApp } from "https://www.gstatic.com/firebasejs/13.4.0/firebase-app.js"; // switches firebase on
import { getAuth, GoogleAuthProvider, signInWithPopup, signOut, setPersistence, inMemoryPersistence } // getAuth gets the manager that checks who's allowed in
 // GoogleAuthProvider allows users in using their Google account
 // signInWithPopup opens a popup window for the user to sign in with their Google account
 // signOut clears Firebase's temporary login in the browser once Flask has created its own session
 // setPersistence + inMemoryPersistence stop Firebase saving the login in the browser (Flask's cookie is the only record)
from "https://www.gstatic.com/firebasejs/13.4.0/firebase-auth.js";

// Your web app's Firebase configuration
const firebaseConfig = {
 apiKey: "AIzaSyCD8FbgL3b_0uruPSJx4G29PoeF_rQ7E2E",
 authDomain: "cutconnect-oauth.firebaseapp.com",
 projectId: "cutconnect-oauth",
 storageBucket: "cutconnect-oauth.firebasestorage.app",
 messagingSenderId: "156653998165",
 appId: "1:156653998165:web:cbfe7bd5feea6093d944dc"
};

// Initialize Firebase app
const app = initializeApp(firebaseConfig); // app switches firebase on and allows the app to use firebase services
const auth = getAuth(app); // uses app to retrieve the authentication service for the app
auth.languageCode = "en"; // the google login window will be in English
const provider = new GoogleAuthProvider(); // the provider for authentication is Google, so users can sign in with their Google account

// NEW: the button starts disabled until the CSRF token has arrived from Flask
const loginButton = document.getElementById("google-login");
loginButton.disabled = true;

// NEW: CSRF token - a random value from Flask that proves the login request came from our own page
let csrfToken = "";
const prepareCsrf = async () => {
 const res = await fetch("/api/csrf", { credentials: "same-origin" }); // asks Flask for a CSRF token
 if (!res.ok) throw new Error("Could not initialise session security");
 csrfToken = (await res.json()).csrfToken; // stores the token so it can be sent with the login request
};

// sign in logic - when someone presses the sign in button
const googleLogin = async () => { // these are the instructions for googlelogin, which is called when the user presses the sign in button
 loginButton.disabled = true; // NEW: stops double clicks while signing in
 document.getElementById("error-msg").textContent = ""; // NEW: clears any old error message
 try { // attempt to sign in with google, if it fails, catch the error and display it to the user
 await setPersistence(auth, inMemoryPersistence); // NEW: Firebase keeps the login in memory only, not in browser storage

 const result = await signInWithPopup(auth, provider); // pop up window opens for user to select their google account
 // the method takes in the authentication service and the provider
 // await means to wait for the user to select their account
 const user = result.user; // google returns the user's name and email and stores in the user variable
 console.log("Signed in as:", user.email); // this shows the user has signed in
 // it displays the user's email in the console (only developer can see)

 let nextPage = "/"; // NEW: where to send the user afterwards ("/" or "/hairprofile")

 try { // try/finally so the Firebase sign out always runs, even if Flask rejects the token
 // Token the Flask backend will verify
 const idToken = await user.getIdToken(); // the token is gotten from google user object
 // confirms that the user is who they are and grants access to the app
 console.log("ID token ready to send to Flask"); // this shows the token is ready to be sent to the backend for verification

 const res = await fetch("/api/session/login", { // waits to send token to FLask backend for verification
 // Flask will then find the user's record or create a new one if it doesn't exist
 method: "POST",
 credentials: "same-origin", // lets the browser accept the session cookie Flask sends back
 headers: {
 "Content-Type": "application/json",
 "X-CSRF-Token": csrfToken // sends the CSRF token so Flask can check it
 },
 body: JSON.stringify({ idToken: idToken }) // NEW: key renamed from id_token to match the Flask route
 });

 const data = await res.json(); // reads Flask's reply
 if (!res.ok) throw new Error(data.error || "Session login failed"); // NEW: if Flask says no, treat it as a failed sign in
 nextPage = data.nextPage; // Flask tells us where to go next
 } finally {
 await signOut(auth); // clears Firebase's temporary login, Flask's session cookie is now the only login record
 }

 window.location.href = nextPage; // redirects the user to the home page, or the hair profile page for new users

 } catch (error) { // displays the error in the console and on the page if the user fails to sign in
 console.error(error.code, error.message);
 document.getElementById("error-msg").textContent =
 "Sign in failed. Please try again.";
 loginButton.disabled = false; // lets the user try again
 }
};

// below finds the google login button and runs the googleLogin function when the button is clicked
loginButton.addEventListener("click", googleLogin);

// get the CSRF token as soon as the page loads, then enable the button
prepareCsrf()
 .then(() => { loginButton.disabled = false; })
 .catch((error) => {
 console.error(error.message);
 document.getElementById("error-msg").textContent =
 "Could not start sign in. Please refresh the page.";
 });