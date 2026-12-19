package io.github.kavindajayathilake.clipbridge

import android.os.Bundle
import androidx.activity.ComponentActivity
import androidx.activity.compose.setContent
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.material3.Surface
import androidx.compose.ui.Modifier
import io.github.kavindajayathilake.clipbridge.theme.ClipBridgeTheme

class MainActivity : ComponentActivity() {
    override fun onCreate(savedInstanceState: Bundle?) {
        super.onCreate(savedInstanceState)
        // A tablet that is not paired yet gets the step-by-step guide.
        val needsSetup = Store.token(this) == null
        setContent {
            ClipBridgeTheme {
                Surface(Modifier.fillMaxSize()) {
                    if (needsSetup) OnboardingFlow() else PairingScreen()
                }
            }
        }
    }
}
